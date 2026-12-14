"""Qwen3-TTS inference with an optional local rank-4 speaker adapter."""

import json
import math
from dataclasses import replace
from pathlib import Path

import soundfile as sf
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from torch import nn

CFG = json.loads(Path(__file__).with_name("recipe.json").read_text(encoding="utf8"))


def load_base(path, device):
    from qwen_tts import Qwen3TTSModel

    if (
        not (path / "speech_tokenizer" / "model.safetensors").is_file()
        or not (path / "model.safetensors").is_file()
    ):
        raise ValueError("Missing local Qwen weights. First run the models download command.")
    if device.startswith("cuda") and (
        not torch.cuda.is_available() or not torch.cuda.is_bf16_supported()
    ):
        raise ValueError("Select a BF16 CUDA GPU or pass --device cpu.")
    dtype = torch.float32 if device == "cpu" else torch.bfloat16
    q = Qwen3TTSModel.from_pretrained(
        str(path.resolve()),
        device_map=device,
        dtype=dtype,
        attn_implementation="sdpa",
        local_files_only=True,
    )
    if q.model.config.tts_model_type != "base":
        raise ValueError("A Qwen3-TTS Base checkpoint is required.")
    return q


class AdaptLinear(nn.Module):
    def __init__(self, linear, rank):
        super().__init__()
        self.base = linear
        self.a = nn.Parameter(torch.empty(rank, linear.in_features, device=linear.weight.device))
        self.b = nn.Parameter(torch.zeros(linear.out_features, rank, device=linear.weight.device))
        nn.init.kaiming_uniform_(self.a, a=math.sqrt(5))

    def forward(self, x):
        return self.base(x) + F.linear(F.linear(x, self.a.to(x.dtype)), self.b.to(x.dtype))


def adapt(q, rank=CFG["rank"]):
    q.model.eval().requires_grad_(False)
    items = {}
    for i in range(
        len(q.model.talker.model.layers) - CFG["layers"],
        len(q.model.talker.model.layers),
    ):
        attn = q.model.talker.model.layers[i].self_attn
        for name in CFG["projections"]:
            m = AdaptLinear(getattr(attn, name), rank)
            setattr(attn, name, m)
            items[f"layer{i}.{name}.a"] = m.a
            items[f"layer{i}.{name}.b"] = m.b
    return items


def make_prompt(vector, dtype=torch.bfloat16):
    from qwen_tts.inference.qwen3_tts_model import VoiceClonePromptItem

    return VoiceClonePromptItem(
        ref_code=None,
        ref_spk_embedding=vector.to(dtype=dtype),
        x_vector_only_mode=True,
        icl_mode=False,
        ref_text=None,
    )


@torch.no_grad()
def restore(path, items):
    state = load_file(str(path), device="cpu")
    if set(state) != set(items) | {"speaker"}:
        raise ValueError("Not a Speak Practice Kit adapter.")
    for n, v in items.items():
        if v.shape != state[n].shape or not torch.isfinite(state[n]).all():
            raise ValueError(f"Invalid adapter tensor {n}.")
        v.copy_(state[n])
    speaker = state["speaker"]
    if speaker.numel() != next(iter(items.values())).shape[-1] or not torch.isfinite(speaker).all():
        raise ValueError("Invalid speaker tensor.")
    return speaker.flatten().to(next(iter(items.values())).device)


class Qwen:
    def __init__(self, base, device, adapter=None, reference=None, transcript=None, seed=400):
        if not (adapter or reference):
            raise ValueError("Provide a local adapter or consented reference audio.")
        if transcript and not reference:
            raise ValueError("A transcript needs reference audio.")
        self.model = q = load_base(base, device)
        self.seed = seed
        prompt = None
        if reference:
            if not reference.is_file():
                raise ValueError("Missing local reference.")
            text = transcript.read_text(encoding="utf-8-sig").strip() if transcript else None
            prompt = q.create_voice_clone_prompt(
                ref_audio=str(reference.resolve()),
                ref_text=text,
                x_vector_only_mode=not text,
            )[0]
        if adapter:
            vector = restore(adapter, adapt(q)).to(q.model.dtype)
            prompt = (
                replace(prompt, ref_spk_embedding=vector)
                if prompt
                else make_prompt(vector, q.model.dtype)
            )
        self.prompt = prompt

    @torch.inference_mode()
    def render(self, texts, paths):
        cfg = CFG["decode"]
        if not texts or len(texts) != len(paths) or len(texts) > 4:
            raise ValueError("A synthesis batch needs 1–4 text/output pairs.")
        torch.manual_seed(self.seed)
        waves, sr = self.model.generate_voice_clone(
            text=texts,
            language=CFG["language"],
            voice_clone_prompt=[self.prompt] * len(texts),
            non_streaming_mode=True,
            do_sample=True,
            top_k=cfg["top_k"],
            temperature=cfg["temperature"],
            subtalker_dosample=True,
            subtalker_top_k=cfg["subtalker_top_k"],
            subtalker_temperature=cfg["subtalker_temperature"],
            max_new_tokens=min(800, max(75, max(len(t.split()) for t in texts) * 11 + 35)),
        )
        if sr != CFG["sample_rate"]:
            raise ValueError("Unexpected Qwen output sample rate.")
        for w, f in zip(waves, paths, strict=True):
            f.parent.mkdir(exist_ok=True, parents=True)
            sf.write(f, w, sr, subtype="PCM_16", format="WAV")
