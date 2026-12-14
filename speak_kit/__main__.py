"""Local English speech tools. Use a subcommand's --help for details."""

import argparse
import json
import os
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .corpus import clean, prepare, read_manifest
from .jobs import Queue, exclusive, voice_id
from .lessons import lesson
from .models import LOCK, download, verify

ROOT = Path(".private")
CFG = json.loads(Path(__file__).with_name("recipe.json").read_text(encoding="utf8"))


def parser():
    p = argparse.ArgumentParser(prog="speak-kit", description=__doc__)
    cmds = p.add_subparsers(dest="command", required=True)
    cmds.add_parser(
        "doctor", help="Report dependencies without paths, account or device identifiers."
    )
    model = cmds.add_parser("models", help="Fetch or verify immutable model files.")
    model.add_argument("action", choices=["download", "verify"])
    model.add_argument("name", choices=sorted(LOCK))
    model.add_argument("--dir", type=Path)
    clip = cmds.add_parser("prepare", help="Cut mono 24 kHz training WAVs using a reviewed TSV.")
    clip.add_argument("sheet", type=Path)
    clip.add_argument("--out", type=Path, default=ROOT / "clips")
    check = cmds.add_parser(
        "check", help="Validate a local dataset and its train/validation split."
    )
    check.add_argument("manifest", type=Path)
    plan = cmds.add_parser("plan", help="Validate a lesson locally, without running a model.")
    plan.add_argument("lesson", type=Path)
    review = cmds.add_parser("review", help="Transcribe locally and optionally compare words.")
    review.add_argument("audio", type=Path)
    review.add_argument("--whisper", type=Path, default=ROOT / "whisper")
    review.add_argument("--vosk", type=Path)
    review.add_argument("--expected")
    review.add_argument("--out", type=Path, required=True)
    compare = cmds.add_parser(
        "compare", help="Compare two consented clips locally with Resemblyzer."
    )
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    cmds.add_parser("devices", help="List Windows playback ports locally.")
    play = cmds.add_parser(
        "play", help="Play a WAV to the virtual output. Does not change defaults."
    )
    play.add_argument("wav", type=Path)
    for cmd, summary in (
        ("train", "Train a local rank-4 adapter."),
        ("say", "Render a single file."),
        ("batch", "Render a lesson, reusing the local queue."),
        ("serve", "Pair the Windows virtual output and local queue with the browser panel."),
    ):
        task = cmds.add_parser(cmd, help=summary)
        task.add_argument("--base", type=Path, default=ROOT / "qwen")
        task.add_argument("--device", choices=["cpu", "cuda:0"], default="cpu")
        if cmd == "train":
            task.add_argument("manifest", type=Path)
            task.add_argument("--out", type=Path, default=ROOT / "trained")
            task.add_argument("--batch", type=int, default=CFG["batch"])
            task.add_argument("--epochs", type=int, default=CFG["epochs"])
            continue
        task.add_argument("--adapter", type=Path)
        task.add_argument("--reference", type=Path, help="Local WAV with permission to synthesize.")
        task.add_argument("--transcript", type=Path, help="UTF-8 reference transcript for ICL.")
        task.add_argument("--seed", type=int, default=CFG["decode"]["seed"])
        if cmd == "say":
            task.add_argument("--text", required=True)
            task.add_argument("--out", type=Path, required=True)
        else:
            task.add_argument("--batch", type=int, choices=range(1, 5), default=4)
            task.add_argument("--work", type=Path, default=ROOT / "queue")
            if cmd == "batch":
                task.add_argument("lesson", type=Path)
    return p


def doctor():
    print("Python", sys.version.split()[0], sys.platform)
    for name in (
        "torch",
        "torchaudio",
        "transformers",
        "qwen-tts",
        "safetensors",
        "soundfile",
        "faster-whisper",
        "vosk",
        "Resemblyzer",
        "espeakng-loader",
    ):
        try:
            print(name, version(name))
        except PackageNotFoundError:
            print(name, "optional, absent")
    if sys.platform == "win32":
        try:
            from .winmm import matching_out

            matching_out()
            print("Virtual playback port: available")
        except (ImportError, RuntimeError, OSError):
            print("Virtual playback port: not confirmed")


def route(args):
    cmd = args.command
    if cmd == "doctor":
        return doctor()
    if cmd == "models":
        return (download if args.action == "download" else verify)(
            args.name, args.dir or ROOT / args.name
        )
    if cmd == "plan":
        print(len(lesson(args.lesson)), "utterances. No model or microphone used.")
        return
    if cmd in ("check", "prepare"):
        rows = read_manifest(args.manifest) if cmd == "check" else prepare(args.sheet, args.out)
        print({k: sum(row["use"] == k for row in rows) for k in ("train", "valid")})
        return
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    if cmd == "review":
        from .review import review

        return review(args.audio, args.out, args.whisper, args.vosk, args.expected)
    if cmd == "compare":
        from .review import similarity

        print("Cosine similarity:", similarity(args.first, args.second))
        return
    if cmd in ("play", "devices", "serve"):
        if sys.platform != "win32":
            raise RuntimeError(
                "WinMM output requires Windows. Use say or batch to export files here."
            )
        from .winmm import matching_out, play, ports

        if cmd == "devices":
            for port in ports():
                print(port["id"], port["name"])
            return
        matching_out()
        if cmd == "play":
            print(play(matching_out(), args.wav)["state"])
            return
    if cmd == "train":
        from .training import train

        metrics = train(args)
        print("Selected step:", metrics["selected_step"], "validation:", metrics["valid_after"])
        return
    if not args.adapter and not args.reference:
        raise ValueError("Specify --adapter or --reference.")
    if cmd == "say" and (args.out.suffix.lower() != ".wav" or args.out.exists()):
        raise ValueError("Select an unused .wav output file.")
    tasks = lesson(args.lesson) if cmd == "batch" else []
    from .engine import Qwen

    voice = Qwen(args.base, args.device, args.adapter, args.reference, args.transcript, args.seed)
    if cmd == "say":
        voice.render([clean(args.text, 470)], [args.out])
        print("Written one WAV.")
        return
    root = args.work / voice_id(args.adapter, args.reference, args.transcript, args.seed)
    with exclusive(root):
        queue = Queue(root, voice, args.batch)
        if cmd == "batch":
            for i in range(0, len(tasks), 100):
                queue.enqueue(tasks[i : i + 100])
            while queue.step():
                pass
            states = queue.status([task["key"] for task in tasks])["jobs"]
            if not all(job["state"] == "done" for job in states):
                raise RuntimeError("Some requested WAVs failed. Check local resources and retry.")
            print(f"{len(states)} WAVs ready under {root}")
        else:
            from .bridge import serve

            serve(queue, lambda path, delay: play(matching_out(), path, delay))


def main():
    args = parser().parse_args()
    try:
        route(args)
    except (OSError, ValueError, RuntimeError, KeyError, ImportError) as exc:
        sys.exit(f"speak-kit: {exc}")


if __name__ == "__main__":
    main()
