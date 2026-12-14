"""Convert a local lesson into safe queue requests."""

import json
from hashlib import sha256

from .corpus import clean


def lesson(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    prefix = "lesson_" + sha256(path.read_bytes()).hexdigest()[:12]
    jobs = []
    for part in ("story", "words", "dialogue"):
        rows = data.get(part, [])
        if not isinstance(rows, list):
            raise ValueError("Each lesson section must be a list.")
        for i, row in enumerate(rows, 1):
            if part == "dialogue":
                clean(row["question"])
                row = row["reply"]
            jobs.append(dict(key=f"{prefix}_{part}_{i:02}", text=clean(row, 470), priority=0))
    if not jobs:
        raise ValueError("No lines in the lesson.")
    return jobs
