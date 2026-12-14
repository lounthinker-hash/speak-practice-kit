"""Turn local ASR timecodes into a review sheet. Inspect all timestamps and speakers before use."""

import argparse
import csv
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--train",
        type=Path,
        required=True,
        nargs="+",
        help="One WAV per source, each next to its review JSON.",
    )
    parser.add_argument("--valid", type=Path, required=True, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    for split, files in (("train", args.train), ("valid", args.valid)):
        for path in files:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,55}", path.stem) or not path.is_file():
                raise ValueError("Use short anonymous file stems for your recordings.")
            review = json.loads(path.with_suffix(".json").read_text(encoding="utf-8-sig"))
            for i, segment in enumerate(review["segments"], 1):
                text = segment["text"].strip()
                if text.startswith(("=", "+", "-", "@")):
                    text = "'" + text
                rows.append(
                    [
                        f"{path.stem}-{i:03}",
                        path.stem,
                        path.resolve().relative_to(args.out.parent.resolve()).as_posix(),
                        segment["start"],
                        segment["end"],
                        split,
                        text,
                    ]
                )
    with args.out.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(["id", "source", "audio", "start", "end", "use", "text"])
        writer.writerows(rows)
    print(f"{len(rows)} draft cuts. Review text, boundaries and speaker before preparing.")


if __name__ == "__main__":
    main()
