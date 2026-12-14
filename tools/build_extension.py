"""Bundle only reviewed extension sources, without local configuration or Git history."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

FILES = (
    "manifest.json",
    "activate.js",
    "practice-runner.js",
    "preview.html",
    "mic-check.html",
    "mic-check.js",
)
ROOT = Path(__file__).resolve().parents[1]


def write_zip(target, files):
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "x") as archive:
        for name, source in sorted(files.items()):
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_DEFLATED
            data = source.read_bytes()
            if source.suffix not in {".wav", ".safetensors"}:
                data = data.replace(b"\r\n", b"\n")
            archive.writestr(info, data)
    print(hashlib.sha256(target.read_bytes()).hexdigest(), target.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("dist/speak-practice-panel.zip"))
    files = {name: ROOT / "browser" / name for name in FILES}
    files["LICENSE"] = ROOT / "LICENSE"
    write_zip(p.parse_args().out, files)
