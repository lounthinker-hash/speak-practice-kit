"""Check the Git index, including staged content ignored by the working-tree rules."""

import hashlib
import re
import subprocess
import sys
from pathlib import PurePosixPath

ALLOWED_SUFFIXES = {".py", ".js", ".cjs", ".md", ".toml", ".yml", ".html", ".svg", ".tsv"}
ALLOWED_JSON = {
    "examples/lesson.json",
    "speak_kit/models.lock.json",
    "speak_kit/recipe.json",
    "models/demo.json",
    "browser/manifest.json",
}
OTHER = {".gitattributes", ".gitignore", "LICENSE", "models/LICENSE-APACHE-2.0", "models/NOTICE"}
BLOCKED = {
    "data",
    "logs",
    "audio",
    "models-private",
    "uploads",
    "downloads",
    "recordings",
    "profiles",
    "dist",
    "output",
    "weights",
    ".private",
    "private",
    "cache",
    "artifacts",
}
PATTERNS = {
    "home or drive path": r"(?i)(?:\b[a-z]:[\\/](?!/)|/(?:Users|home)/[^/\\\s]+/)",
    "email": r"(?i)[a-z0-9_.+-]+@[a-z0-9-]+\.[a-z]{2,}",
    "key material": r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
    "access token": r"(?:gh[pousr]_|github_pat_|hf_|sk-(?:proj-)?)[A-Za-z0-9_-]{22,}",
    "bearer value": r"(?i)Bearer\s+[A-Za-z0-9_.=-]{15,}",
    "jwt": r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    "personal number": r"(?<![a-zA-Z0-9])(?:1[3-9]\d{9}|\d{17}[\dXx])(?![a-zA-Z0-9])",
    "account dump": r'(?i)"(?:userId|schoolId|studentId|userName|phone|cookie|password|sessionId)"\s*:\s*["\d]',
    "signed links": r"(?i)https?://[^\s'\"<>]+[?&](?:signature|token|access_token|x-amz-signature)=",
}


def git(*args):
    return subprocess.check_output(["git", *args])


REVIEWED_IMAGES = {
    "docs/images/career-topics.jpg": "bde340e67470ee5f89d69f80d7451cf6be6edb9f5c69d3e5af8aba21312e7162",
    "docs/images/exercise-filter.jpg": "523632bc9aba6cad6fb8286e1d93ab311993d4da2479b78e3ead692498eb674d",
    "docs/images/floating-panel.png": "5123d98cce9527155e1b80f27eec1ff086d6441630cf7149b31a162d28c8b8bc",
    "docs/images/start-chat.jpg": "2d172e0fad2662d60e344ff8e33cca72a1e78dfaa7d8ffd52d0057654da9d2d9",
}


def check():
    errors = []
    total = 0
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        meta, filename = record.split(b"\t", 1)
        mode, oid, stage = meta.decode().split()
        name = filename.decode("utf-8")
        path = PurePosixPath(name)
        total += 1
        if name in REVIEWED_IMAGES:
            digest = hashlib.sha256(git("cat-file", "blob", oid)).hexdigest()
            if mode != "100644" or stage != "0" or digest != REVIEWED_IMAGES[name]:
                errors.append((name, "image changed, privacy review required"))
            continue
        if (
            mode not in ("100644", "100755")
            or stage != "0"
            or any(part.lower() in BLOCKED for part in path.parts)
            or (name not in OTHER | ALLOWED_JSON and path.suffix not in ALLOWED_SUFFIXES)
        ):
            errors.append((name, "unexpected path or file type"))
            continue
        raw = git("cat-file", "blob", oid)
        if len(raw) > 180000 or b"\0" in raw:
            errors.append((name, "binary or unusually large"))
            continue
        content = raw.decode("utf8")
        for category, pattern in PATTERNS.items():
            if re.search(pattern, name + "\n" + content):
                errors.append((name, category))
    if not total:
        raise RuntimeError("No staged files to review.")
    if errors:
        for name, category in errors:
            print(name, category, file=sys.stderr)
        raise SystemExit(1)
    print(f"Checked {total} indexed files. Manually inspect content and commit metadata too.")


if __name__ == "__main__":
    check()
