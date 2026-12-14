"""Local, unprompted English transcription. Outputs are private by default."""

import json
import math
import re
from pathlib import Path


def normalized(text):
    return re.findall("[a-z0-9]+(?:'[a-z]+)?", text.lower().replace("’", "'"))


def word_error(reference, hypothesis):
    a, b = normalized(reference), normalized(hypothesis)
    if not a:
        raise ValueError("Reference must contain words.")
    row = list(range(len(b) + 1))
    for i, token in enumerate(a, 1):
        nxt = [i]
        for j, candidate in enumerate(b, 1):
            nxt.append(min(row[j] + 1, nxt[-1] + 1, row[j - 1] + (token != candidate)))
        row = nxt
    return round(row[-1] / len(a), 5)


def review(audio: Path, out: Path, whisper, vosk=None, expected=None):
    from faster_whisper import WhisperModel

    if not audio.is_file() or not whisper.is_dir() or out.exists() or out.suffix != ".json":
        raise ValueError("Use local audio, local model and an unused JSON output path.")
    recognizer = WhisperModel(
        str(whisper), device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True
    )
    segments, _ = recognizer.transcribe(
        str(audio),
        language="en",
        beam_size=5,
        condition_on_previous_text=False,
        word_timestamps=True,
    )
    rows = [
        {
            "start": round(s.start, 3),
            "end": round(s.end, 3),
            "text": s.text.strip(),
            "words": [[round(w.start, 3), round(w.end, 3), w.word.strip()] for w in s.words or []],
        }
        for s in segments
    ]
    text = " ".join(s["text"] for s in rows)
    result = {"whisper": text, "segments": rows}
    if vosk:
        result["vosk"] = secondary(audio, vosk)
    if expected:
        result["wer"] = {
            k: word_error(expected, result[k]) for k in ("whisper", "vosk") if k in result
        }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
    print("Segments:", len(rows), "WER:", result.get("wer", "not requested"))


def secondary(audio, folder):
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    from vosk import KaldiRecognizer, Model, SetLogLevel

    if not folder.is_dir():
        raise ValueError("Supply a local Vosk folder.")
    SetLogLevel(-1)
    decoder = KaldiRecognizer(Model(str(folder)), 16000)
    data, rate = sf.read(audio, dtype="float32", always_2d=True)
    gcd = math.gcd(rate, 16000)
    samples = resample_poly(data.mean(axis=1), 16000 // gcd, rate // gcd)
    raw = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    chunks = []
    for i in range(0, len(raw), 8000):
        if decoder.AcceptWaveform(raw[i : i + 8000]):
            chunks.append(json.loads(decoder.Result())["text"])
    chunks.append(json.loads(decoder.FinalResult())["text"])
    return " ".join(s for s in chunks if s)


def similarity(first, second):
    import numpy as np
    from resemblyzer import VoiceEncoder, preprocess_wav

    encoder = VoiceEncoder(device="cpu", verbose=False)

    def embed(clip):
        wav = preprocess_wav(clip)
        if not len(wav):
            raise ValueError("No voiced audio.")
        return encoder.embed_utterance(wav)

    a, b = embed(first), embed(second)
    return round(float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))), 5)
