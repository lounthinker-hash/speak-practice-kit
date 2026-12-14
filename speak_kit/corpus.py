"""Prepare single-speaker, source-disjoint train/validation WAV files."""

import csv
import hashlib
import json
import math
import re
import sys
import wave
from array import array
from pathlib import Path

KEY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}")
RESERVED = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.I)


def key(value):
    if not isinstance(value, str) or not KEY.fullmatch(value) or RESERVED.fullmatch(value):
        raise ValueError("Use a portable key with 1–96 letters, digits, dashes or underscores.")
    return value


def clean(value, limit=500):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
        raise ValueError(f"Expected 1–{limit} characters of text.")
    return " ".join(value.split())


def relative_file(root, name):
    if not isinstance(name, str) or ":" in name or Path(name).is_absolute():
        raise ValueError("Use a relative local path.")
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Missing file or path outside the input directory.")
    return path


def pcm(path):
    with wave.open(str(path), "rb") as fp:
        if fp.getsampwidth() != 2 or fp.getnchannels() != 1:
            raise ValueError("Use mono PCM16 WAV.")
        rate, count = fp.getframerate(), fp.getnframes()
        if not 8000 <= rate <= 96000 or not 0.4 <= count / rate <= 30:
            raise ValueError("Expected a clip of 0.4 to 30 seconds at 8–96 kHz.")
        data = fp.readframes(count)
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    if len(samples) != count or max(map(abs, samples)) < 100:
        raise ValueError("Truncated or near-silent audio.")
    return data, rate


def read_manifest(path: Path):
    groups, keys, digests, result = {}, set(), set(), []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            group, split, name = key(row["source"]).lower(), row["use"], key(row["id"])
            audio = relative_file(path.parent, row["audio"])
            if split not in ("train", "valid") or groups.setdefault(group, split) != split:
                raise ValueError("Invalid split or a source occurs in both splits.")
            data, _ = pcm(audio)
            digest = hashlib.sha256(data).digest()
            if name.lower() in keys or digest in digests:
                raise ValueError("Duplicate clip id or waveform.")
            keys.add(name.lower())
            digests.add(digest)
            result.append(
                dict(
                    id=name,
                    audio=str(audio),
                    use=split,
                    source=group,
                    text=clean(row["text"]),
                )
            )
        except (KeyError, ValueError, TypeError, wave.Error, EOFError) as exc:
            raise ValueError(f"Invalid manifest row {number}: {exc}") from exc
    if set(groups.values()) != {"train", "valid"}:
        raise ValueError("Supply both train and valid clips from different sources.")
    return result


def prepare(sheet: Path, out: Path):
    """Cut consented, manually reviewed utterances. One source file per source id."""
    if out.exists() and any(out.iterdir()):
        raise ValueError("Output must be empty.")
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    out.mkdir(exist_ok=True, parents=True)
    rows, origins, files, seen = [], {}, {}, set()
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            source = key(row["source"]).lower()
            stem = key(row["id"])
            audio = relative_file(sheet.parent, row["audio"])
            if (
                origins.setdefault(source, audio) != audio
                or files.setdefault(audio, source) != source
            ):
                raise ValueError("Each original recording must have exactly one source id.")
            if stem.lower() in seen:
                raise ValueError("Duplicate clip id.")
            seen.add(stem.lower())
            start, end = float(row["start"]), float(row["end"])
            with sf.SoundFile(audio) as inp:
                rate = inp.samplerate
                if not (0 <= start < end <= len(inp) / rate and 0.4 <= end - start <= 30):
                    raise ValueError(f"Invalid clip times for {stem}.")
                inp.seek(round(start * rate))
                data = inp.read(
                    round(end * rate) - round(start * rate),
                    dtype="float32",
                    always_2d=True,
                ).mean(1)
            if not np.isfinite(data).all() or abs(data).max() < 0.005:
                raise ValueError(f"Invalid or silent audio in {stem}.")
            divisor = math.gcd(rate, 24000)
            mono = resample_poly(data, 24000 // divisor, rate // divisor)
            sf.write(out / (stem + ".wav"), np.clip(mono, -1, 1), 24000, subtype="PCM_16")
            rows.append(
                dict(
                    id=stem,
                    source=source,
                    use=row["use"],
                    audio=stem + ".wav",
                    text=clean(row["text"]),
                )
            )
    manifest = out / "manifest.jsonl"
    manifest.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
    )
    return read_manifest(manifest)
