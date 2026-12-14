"""Fetch only the immutable files listed in the model lock. No Hub token required."""

import hashlib
import json
from pathlib import Path

LOCK = json.loads(Path(__file__).with_name("models.lock.json").read_text(encoding="utf-8"))


def verify(name, directory):
    files = LOCK[name]["files"]
    errors = []
    for relative, expect in files.items():
        path = directory / relative
        if not path.is_file() or path.stat().st_size != expect["size"]:
            errors.append(relative)
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != expect["sha256"]:
            errors.append(relative)
    if errors:
        raise ValueError("Missing or modified files: " + ", ".join(errors))
    print(f"{name}: {len(files)} SHA-256 checks passed ({LOCK[name]['revision']})")


def download(name, directory):
    if name == "vosk":
        archive_model(LOCK[name], directory)
        return verify(name, directory)
    from huggingface_hub import snapshot_download

    item = LOCK[name]
    snapshot_download(
        repo_id=item["repo"],
        revision=item["revision"],
        local_dir=directory,
        allow_patterns=list(item["files"]),
        token=False,
    )
    verify(name, directory)


def archive_model(item, directory):
    """Verify the full archive first, then extract precisely the locked set of members."""
    import shutil
    import tempfile
    import urllib.request
    import zipfile

    directory.parent.mkdir(exist_ok=True, parents=True)
    if directory.exists() and any(directory.iterdir()):
        raise ValueError("Choose an empty Vosk directory or verify an existing installation.")
    with tempfile.TemporaryDirectory(dir=directory.parent) as staging:
        archive = Path(staging) / "model.zip"
        with urllib.request.urlopen(item["url"], timeout=60) as response, archive.open("xb") as f:
            if not response.geturl().startswith("https://"):
                raise ValueError("Expected an HTTPS model URL.")
            shutil.copyfileobj(response, f)
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != item["archive_sha256"]:
                raise ValueError("Unexpected model archive digest.")
        with zipfile.ZipFile(archive) as z:
            for relative in item["files"]:
                target = directory / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(item["revision"] + "/" + relative) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
