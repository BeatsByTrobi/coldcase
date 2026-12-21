"""Remember which projects have cases, so the dashboard can find them."""
import json
import os
from pathlib import Path


def home():
    return Path.home() / ".coldcase"


def load():
    try:
        paths = json.loads((home() / "projects.json").read_text(encoding="utf-8"))
        return [p for p in paths if isinstance(p, str)]
    except (OSError, ValueError, TypeError):
        return []


def remember(root):
    paths = load()
    if str(root) in paths:
        return
    home().mkdir(parents=True, exist_ok=True)
    tmp = home() / "projects.tmp"
    tmp.write_text(json.dumps(paths + [str(root)], indent=1), encoding="utf-8")
    tmp.replace(home() / "projects.json")


def write_private(path, data):
    """Save JSON that only its owner can read, all or nothing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    # Owner-only from the start (Windows relies on the profile folder instead).
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        json.dump(data, out)
    tmp.replace(path)
