"""Package only a verified release sample. Never glob a training directory."""

import argparse
import json
from pathlib import Path

from build_extension import write_zip
from check_demo import ROOT, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="Folder with the original synthetic release files."
    )
    parser.add_argument("--out-dir", type=Path, default=Path("dist"))
    args = parser.parse_args()
    verify(args.directory)
    source = ROOT / "models"
    metadata = json.loads((source / "demo.json").read_text(encoding="utf-8"))
    files = {name: source / name for name in ("NOTICE", "LICENSE-APACHE-2.0", "demo.json")}
    files.update({name: args.directory / name for name in ("sample.wav", "adapter.safetensors")})
    files["recipe.json"] = ROOT / "speak_kit/recipe.json"
    files["models.lock.json"] = ROOT / "speak_kit/models.lock.json"
    write_zip(args.out_dir / metadata["artifact"], files)


if __name__ == "__main__":
    main()
