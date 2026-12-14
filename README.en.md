<p align="center"><img alt="Speak Practice Kit browser floating panel preview" src="docs/panel.svg" width="100%"></p>

# Speak Practice Kit

[简体中文](README.md) · [**Live Panel Preview**](https://lounthinker-hash.github.io/speak-practice-kit/browser/preview.html) · [Panel Screenshots (中文)](docs/cases.md) · [Browser Panel Guide](browser/README.md) · [Model Card](models/README.md) · [Training Guide](docs/training.md) · [Privacy](SECURITY.md)

> Generate English practice lines locally with Qwen3-TTS (rank-4 LoRA adapter), check transcripts offline with Whisper/Vosk, and rehearse short conversations. An optional Edge/Chrome floating panel routes audio over a Windows virtual audio cable for environments where synthetic speech is permitted.

`457 KiB rank-4 adapter` · `Offline inference & review` · `MIT code / Apache-2.0 demo adapter`

---

## Two ways to start

| Path | Best for | Requirements | Where to begin |
| --- | --- | --- | --- |
| **A. 30-second panel preview (zero setup)** | Exploring the extension UI & state machine | Any modern browser (no login, model, mic, or network) | Open [**Live Panel Preview**](https://lounthinker-hash.github.io/speak-practice-kit/browser/preview.html), or grab `speak-practice-panel.zip` from [Releases](../../releases) and open [`browser/preview.html`](browser/preview.html) |
| **B. Local TTS & transcript review** | Generating English WAVs or adapting a local voice | Python 3.11+, Qwen3-TTS Base (~4.54 GB), demo adapter | Follow [Reproduce the synthetic voice](#reproduce-the-synthetic-voice) below |

The offline preview runs five simulated steps: click **Check progress**, start or pause anytime, and click **Start / Resume**.

---

## Reproduce the synthetic voice

Use Python 3.11 in a fresh virtual environment at the repository root. The first download fetches about 4.54 GB from the official [Qwen3-TTS-12Hz-1.7B-Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) repository with per-file SHA-256 verification. After download, inference runs offline.

```sh
python -m pip install -e ".[qwen,synthetic]"
python -m speak_kit models download qwen
python tools/synthetic_corpus.py
python -m speak_kit check .private/formant/manifest.jsonl
python -m speak_kit train .private/formant/manifest.jsonl --device cpu
python -m speak_kit say --adapter .private/trained/adapter.safetensors --text "Please check the map before we leave." --out .private/first.wav
python -m speak_kit batch examples/lesson.json --adapter .private/trained/adapter.safetensors
```

This path uses eSpeak NG to synthesize all ten training clips without a microphone.

**Prefer to skip training?** Download `speak-kit-synthetic-v0.1.0.zip` from [Releases](../../releases), unpack it into `.private/demo`, verify with `python tools/check_demo.py .private/demo`, and pass `.private/demo/adapter.safetensors` as `--adapter`. Personal voices, speaker embeddings, platform credentials, and real question banks are excluded.

---

## Optional workflows & browser panel

<p align="center"><img src="docs/images/floating-panel.png" width="490" alt="Paused floating panel for interview speaking rehearsal"></p>

- **Offline transcript review:** Install `.[hub,review]`, download `whisper` (and optionally `vosk`) via `models download`, and run:
  `python -m speak_kit review .private/first.wav --vosk .private/vosk --out .private/review.json`
  Transcription runs locally; the reference phrase is only used for scoring when supplied.
- **Train a voice with permission:** Inspect a TSV such as [examples/cuts.tsv](examples/cuts.tsv) (one source per recording, separate recordings for validation), then run `prepare`, `check`, and `train`. See the [training guide](docs/training.md). Treat every adapter, reference, and embedding as private.
- **Authorized Edge / Chrome panel:** Load the unpacked `browser/` directory. The extension accesses the active tab only after clicking the toolbar icon (targeting the Chinese practice list and AI companion homepage). On Windows, route playback to `CABLE Input`, select `CABLE Output` for capture, verify with `browser/mic-check.html`, and run `python -m speak_kit serve --adapter .private/trained/adapter.safetensors` (keep the pairing code private). Use synthetic audio only when the platform and instructor explicitly allow it, and never present generated speech as a live performance.
- **Development & tests:** Run `python -m unittest discover -s tests` and `node --test tests/panel.test.cjs` (core tests need no cloud accounts or model downloads). See [CONTRIBUTING.md](CONTRIBUTING.md), [troubleshooting](docs/troubleshooting.md), and [privacy notes](SECURITY.md).

---

## Upstream references & licenses

| Upstream project | How it is used here |
| --- | --- |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | Base model, reusable reference prompts, batch inference, plus a rank-4 lightweight adapter |
| [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) | Separating model fetch, inference, training, and serving into independent stages |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | CPU INT8 transcription with word-level timestamps and reproducible run records |
| [Whisper](https://github.com/openai/whisper) · [Vosk](https://alphacephei.com/vosk/models) | Independent decoding that preserves discrepancies for listening back |
| [Resemblyzer](https://github.com/resemble-ai/Resemblyzer) · [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | Optional voice-similarity check and synthetic demo corpus generation |

Code is licensed under [MIT](LICENSE). The synthetic demo adapter is licensed under [Apache-2.0](models/LICENSE-APACHE-2.0). Upstream models, dependencies, and virtual audio drivers remain under their own licenses.
