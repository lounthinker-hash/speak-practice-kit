"""Speaker-vector and low-rank attention adaptation for Qwen3-TTS Base."""

import json
import math
import random

import numpy as np
import soundfile as sf
import torch
import torch.nn.functional as F
from safetensors.torch import save_file
from torch import nn

from .corpus import read_manifest
from .engine import CFG, adapt, load_base, restore


def encode(q, rows):
    from scipy.signal import resample_poly

    data = []
    for row in rows:
        wav, sr = sf.read(row["audio"], dtype="float32")
        if wav.ndim == 2:
            wav = wav.mean(axis=1)
        if sr != 24000:
            divisor = math.gcd(sr, 24000)
            wav = resample_poly(wav, 24000 // divisor, sr // divisor).astype("float32")
        with torch.inference_mode():
            code = q.model.speech_tokenizer.encode([wav], sr=24000).audio_codes[0].cpu().long()
            spk = (
                q.model.extract_speaker_embedding(wav, 24000).cpu().float()
                if row["use"] == "train"
                else None
            )
        data.append(dict(row=row, code=code, spk=spk))
    return data


@torch.no_grad()
def build_input(q, item):
    # Teacher-forcing prefill mirrors Base non_streaming_mode=True with explicit English.
    t = q.model.talker
    conf = q.model.config
    c = conf.talker_config

    def idx(ids):
        return torch.tensor(ids, device=q.device, dtype=torch.long)

    proc = q.processor(text=q._build_assistant_text(item["row"]["text"]), return_tensors="pt")
    ids = proc["input_ids"].to(q.device).reshape(-1)

    def tx(ids):
        return t.text_projection(t.get_text_embeddings()(ids))

    tok = t.get_input_embeddings()
    bos, eos, pad = tx(
        idx([conf.tts_bos_token_id, conf.tts_eos_token_id, conf.tts_pad_token_id])
    ).unsqueeze(1)
    pre = tok(
        idx(
            [
                c.codec_think_id,
                c.codec_think_bos_id,
                c.codec_language_id["english"],
                c.codec_think_eos_id,
            ]
        )
    )
    cp, cb = tok(idx([c.codec_pad_id, c.codec_bos_id])).unsqueeze(1)
    # The speaker vector is added at index 7 by loss_for_batch, after 3 role + 4 language tokens.
    prefix = torch.cat(
        [tx(ids[:3]), pre + pad, pad, bos + cp, tx(ids[3:-5]) + cp, eos + cp, pad + cb]
    )
    codes = item["code"].to(q.device)
    codec = tok(codes[:, 0])
    for i, emb in enumerate(t.code_predictor.get_input_embeddings(), 1):
        codec = codec + emb(codes[:, i])
    full = torch.cat([prefix, codec + pad])
    labels = torch.cat(
        [
            torch.full((len(prefix) - 1,), -100, device=q.device),
            codes[:, 0],
            idx([c.codec_eos_token_id]),
        ]
    )
    return dict(
        x=full,
        y=labels,
        code=codes,
        p=len(prefix) - 1,
        use=item["row"]["use"],
        id=item["row"]["id"],
    )


def loss_for_batch(q, batch, vector):
    t = q.model.talker
    x = nn.utils.rnn.pad_sequence([b["x"] for b in batch], batch_first=True)
    x[:, 7, :] = x[:, 7, :] + vector.to(x.dtype)
    y = nn.utils.rnn.pad_sequence([b["y"] for b in batch], batch_first=True, padding_value=-100)
    mask = (
        torch.arange(x.shape[1], device=q.device)[None, :]
        < torch.tensor([len(b["x"]) for b in batch], device=q.device)[:, None]
    ).long()
    pos, _ = t.get_rope_index(mask)
    h = t.model(
        inputs_embeds=x, position_ids=pos, attention_mask=mask, use_cache=False
    ).last_hidden_state
    valid = y.ne(-100)
    primary = F.cross_entropy(t.codec_head(h[valid]).float(), y[valid])
    hh = []
    cc = []
    for b, each in zip(batch, h):
        take = (
            torch.linspace(
                0,
                len(b["code"]) - 1,
                min(CFG["residual_frames"], len(b["code"])),
                device=q.device,
            )
            .round()
            .long()
        )
        hh.append(each[b["p"] + take])
        cc.append(b["code"][take])
    target_codes = torch.cat(cc)
    residual_logits, _ = t.forward_sub_talker_finetune(target_codes, torch.cat(hh))
    # These 15 logits already select one head per residual codebook. An extra
    # causal shift here would incorrectly compare codebook k with k+1.
    residual = F.cross_entropy(
        residual_logits.float().reshape(-1, residual_logits.shape[-1]),
        target_codes[:, 1:].reshape(-1),
    )
    return primary + CFG["residual_weight"] * residual, primary, residual


@torch.no_grad()
def evaluate(q, data, vector, bs):
    vals = []
    for i in range(0, len(data), bs):
        batch = data[i : i + bs]
        vals.extend([[float(k) for k in loss_for_batch(q, batch, vector)]] * len(batch))
    return np.mean(vals, axis=0).round(5).tolist()


@torch.no_grad()
def save_adapter(path, items, vector):
    state = {n: v.detach().float().cpu().contiguous() for n, v in items.items()}
    state["speaker"] = vector.detach().float().cpu().contiguous()
    save_file(state, str(path))


def train(args):
    if args.batch < 1 or args.epochs < 1:
        raise ValueError("Batch size and epochs must be positive.")
    if args.out.exists() and any(args.out.iterdir()):
        raise ValueError("Choose an empty output directory for a new run.")
    rows = read_manifest(args.manifest)
    torch.manual_seed(CFG["seed"])
    q = load_base(args.base, args.device)
    output = args.out
    output.mkdir(exist_ok=True, parents=True)
    print("encoding segments:", len(rows), flush=True)
    encoded = encode(q, rows)
    initial = torch.stack([v["spk"] for v in encoded if v["spk"] is not None]).mean(0).to(q.device)
    anchor = initial.detach().clone()
    vector = nn.Parameter(initial.clone())
    prepared = [build_input(q, item) for item in encoded]
    train_rows = [b for b in prepared if b["use"] == "train"]
    valid_rows = [b for b in prepared if b["use"] == "valid"]

    torch.manual_seed(CFG["seed"])
    random.seed(CFG["seed"])
    items = adapt(q)
    save_adapter(output / "baseline.safetensors", items, anchor)
    lr_vec = float(anchor.std()) * CFG["speaker_lr_std_factor"]
    opt = torch.optim.AdamW(
        [
            {"params": [vector], "lr": lr_vec, "weight_decay": 0},
            {
                "params": list(items.values()),
                "lr": CFG["adapter_lr"],
                "weight_decay": 0.01,
            },
        ]
    )
    t0 = evaluate(q, train_rows, vector, args.batch)
    v0 = evaluate(q, valid_rows, vector, args.batch)
    hist = [dict(step=0, train=t0, valid=v0)]
    count = sum(x.numel() for x in items.values()) + vector.numel()
    print("baseline", t0, v0, "trainable", count, "speaker_lr", lr_vec, flush=True)
    step = 0
    best = float("inf")
    beststep = 0
    for epoch in range(1, args.epochs + 1):
        order = list(train_rows)
        random.shuffle(order)
        error = []
        for i in range(0, len(order), args.batch):
            loss, ce, residual = loss_for_batch(q, order[i : i + args.batch], vector)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_([vector, *items.values()], CFG["grad_clip"])
            opt.step()
            step += 1
            error.append(float(loss.detach()))
            if step % 5 == 0:
                print(
                    "step",
                    step,
                    "loss",
                    round(float(np.mean(error[-5:])), 4),
                    "GPU GiB",
                    round(torch.cuda.max_memory_allocated() / 2**30, 2)
                    if torch.cuda.is_available()
                    else 0,
                    flush=True,
                )
            if (i + args.batch >= len(order)) or step % 15 == 0:
                val = evaluate(q, valid_rows, vector, args.batch)
                hist.append(
                    dict(
                        epoch=epoch,
                        step=step,
                        train_recent=round(float(np.mean(error[-10:])), 5),
                        valid=val,
                    )
                )
                if val[0] < best:
                    best = val[0]
                    beststep = step
                    save_adapter(output / "adapter.safetensors", items, vector)
                (output / "loss.json").write_text(json.dumps(hist, indent=2), encoding="utf-8")
                print("valid", step, val, "best", beststep, flush=True)
    best_vector = restore(output / "adapter.safetensors", items)
    metrics = dict(
        base=CFG["base"],
        rank=CFG["rank"],
        adapted_layers=CFG["layers"],
        trainable_parameters=count,
        train_segments=len(train_rows),
        valid_segments=len(valid_rows),
        steps=step,
        selected_step=beststep,
        train_before=t0,
        valid_before=v0,
        train_after=evaluate(q, train_rows, best_vector, args.batch),
        valid_after=evaluate(q, valid_rows, best_vector, args.batch),
    )
    (output / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics
