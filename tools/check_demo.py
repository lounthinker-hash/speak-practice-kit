"""Verify the two known synthetic release assets. Personal adapters must never pass."""

import argparse
import json
import struct
import wave
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(directory):
    expected = json.loads((ROOT / "models/demo.json").read_text(encoding="utf-8"))
    for name, digest in expected["files"].items():
        path = directory / name
        if (
            path.is_symlink()
            or not path.is_file()
            or sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError(f"{name} does not match the published synthetic demo.")
    blob = (directory / "adapter.safetensors").read_bytes()
    size = struct.unpack("<Q", blob[:8])[0]
    header = json.loads(blob[8 : 8 + size])
    names = {f"layer{i}.{proj}_proj.{ab}" for i in range(24, 28) for proj in "qv" for ab in "ab"}
    if set(header) != names | {"speaker"} or any(x["dtype"] != "F32" for x in header.values()):
        raise ValueError("Unexpected tensors or metadata.")
    if len(blob) - 8 - size != 4 * expected["parameters"]:
        raise ValueError("Unexpected tensor length.")
    with wave.open(str(directory / "sample.wav"), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 24000):
            raise ValueError("Unexpected sample encoding.")
    print("Verified the synthetic adapter and sample.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    verify(parser.parse_args().directory)
