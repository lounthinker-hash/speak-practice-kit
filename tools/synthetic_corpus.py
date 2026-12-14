"""Make a small synthetic-only English corpus without reading a microphone or user files."""

import argparse
import ctypes as c
import json
import wave
from pathlib import Path

# Newly written scripts. eSpeak NG's standard, formant-based en-us voice reads them.
TRAIN = [
    "The blue train leaves at noon.",
    "Could you hold the door for me?",
    "I packed a map and two pencils.",
    "We can meet by the old clock.",
    "A short walk will clear my head.",
    "Which station is closer to the museum?",
    "Please put the yellow folder on the shelf.",
    "It was raining when the bell rang.",
]
VALID = [
    "The quiet garden is open today.",
    "How far is the next stop?",
]


def make(directory: Path):
    import espeakng_loader as engine

    if directory.exists() and any(directory.iterdir()):
        raise ValueError("Choose an empty directory for synthetic data.")
    directory.mkdir(exist_ok=True, parents=True)
    lib = engine.load_library()
    if lib is None:
        raise RuntimeError("Cannot load eSpeak NG.")
    lib.espeak_Initialize.argtypes = [c.c_int, c.c_int, c.c_char_p, c.c_int]
    rate = lib.espeak_Initialize(2, 0, str(Path(engine.get_data_path()).parent).encode(), 0x8000)
    if rate < 8000:
        raise RuntimeError("Missing eSpeak NG voice data.")
    chunks = []

    @c.CFUNCTYPE(c.c_int, c.POINTER(c.c_short), c.c_int, c.c_void_p)
    def collect(samples, length, _):
        if samples and length > 0:
            chunks.append(c.string_at(samples, length * 2))
        return 0

    lib.espeak_SetSynthCallback(collect)
    lib.espeak_Synth.argtypes = [
        c.c_char_p,
        c.c_size_t,
        c.c_uint,
        c.c_int,
        c.c_uint,
        c.c_uint,
        c.c_void_p,
        c.c_void_p,
    ]
    manifest = []
    try:
        if lib.espeak_SetVoiceByName(b"en-us") != 0:
            raise RuntimeError("The en-us voice is missing.")
        if lib.espeak_SetParameter(1, 155, 0) != 0:
            raise RuntimeError("Cannot set speech rate.")
        for i, text in enumerate(TRAIN + VALID):
            name = f"formant-{i:02}"
            chunks.clear()
            encoded = text.encode("utf-8")
            if lib.espeak_Synth(encoded, len(encoded) + 1, 0, 1, 0, 1, None, None) or not chunks:
                raise RuntimeError("Synthesis failed.")
            with wave.open(str(directory / (name + ".wav")), "wb") as out:
                out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                out.writeframes(b"".join(chunks))
            manifest.append(
                {
                    "id": name,
                    "audio": name + ".wav",
                    "source": name,
                    "text": text,
                    "use": "train" if i < len(TRAIN) else "valid",
                }
            )
    finally:
        lib.espeak_Terminate()
    (directory / "manifest.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in manifest), encoding="utf-8"
    )
    print(f"{len(TRAIN)} train + {len(VALID)} valid, mono {rate} Hz, synthetic en-us")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(".private/formant"))
    make(parser.parse_args().out)
