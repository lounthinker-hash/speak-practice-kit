# Speak Practice Kit

[English (Root)](../README.en.md) · [中文首页](../README.md) · [**Live Panel Preview**](https://lounthinker-hash.github.io/speak-practice-kit/browser/preview.html) · [Panel screenshots](cases.md) · [Model card](../models/README.md) · [Privacy](../SECURITY.md)

Generate English practice lines locally with Qwen3-TTS (rank-4 LoRA adapter), check transcripts offline with Whisper/Vosk, and rehearse short conversations. The optional Edge and Chrome panel works with a Windows virtual audio cable. Start with the online or offline preview if you only want to see the controls.

## Try the panel

Open [**Live Panel Preview**](https://lounthinker-hash.github.io/speak-practice-kit/browser/preview.html), or open [browser/preview.html](../browser/preview.html) from the extracted source or panel zip. No login, model, network access or microphone is needed. The four buttons check progress, start or resume, pause, and collapse the panel. The preview uses five simulated steps.

For an authorized environment, load the unpacked `browser` directory in Edge or Chrome. The extension uses the active tab only after a toolbar click. The current site adapter targets the Chinese practice list and AI companion homepage. Use synthetic audio only when the platform and instructor explicitly allow it. Never present generated speech as a live performance.

## Reproduce the synthetic voice

Use Python 3.11 in a fresh virtual environment at the repository root. The first download retrieves about 4.54 GB from the upstream Qwen repository. This path uses eSpeak NG to synthesize all ten input clips without a microphone.

```sh
python -m pip install -e ".[qwen,synthetic]"
python -m speak_kit models download qwen
python tools/synthetic_corpus.py
python -m speak_kit check .private/formant/manifest.jsonl
python -m speak_kit train .private/formant/manifest.jsonl --device cpu
python -m speak_kit say --adapter .private/trained/adapter.safetensors --text "Please check the map before we leave." --out .private/first.wav
python -m speak_kit batch examples/lesson.json --adapter .private/trained/adapter.safetensors
```

To skip training, unpack the synthetic demo release into `.private/demo`. Run `python tools/check_demo.py .private/demo` and use `.private/demo/adapter.safetensors` as the adapter. The release contains a synthetic example and a WAV for comparison. Personal voices and platform account data are excluded.

## Optional steps

- **Review.** Install `.[hub,review]`. Download `whisper` and optionally `vosk` with `models download`. Run `python -m speak_kit review .private/first.wav --vosk .private/vosk --out .private/review.json`. Transcription runs locally. The reference phrase is only used for scoring if supplied.
- **Train a voice with permission.** Review a TSV like [examples/cuts.tsv](../examples/cuts.tsv), with one source per recording and separate recordings for validation. Use `prepare`, `check` and `train`. See the [training guide](training.md). Treat every adapter, reference and embedding as private.
- **Browser audio.** On Windows, send playback to CABLE Input and select CABLE Output for capture. Verify it with `browser/mic-check.html`. Launch `python -m speak_kit serve --adapter .private/trained/adapter.safetensors`. Keep the pairing code private. The panel reads existing progress and waits for the site to save recordings. Homepage companion turns require manual confirmation.
- **Development.** Run `python -m unittest discover -s tests` and `node --test tests/panel.test.cjs`. The core tests use no cloud accounts or model downloads. See [Contributing](../CONTRIBUTING.md).

Code is [MIT licensed](../LICENSE). The synthetic demo adapter is distributed under [Apache-2.0](../models/LICENSE-APACHE-2.0). Upstream models and tools retain their own licenses.
