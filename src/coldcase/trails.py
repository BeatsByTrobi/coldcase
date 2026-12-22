"""Trails: cases a teammate picked, in order, to learn a codebase.

A trail is a small file in the project, meant to be committed. It names commits
rather than holding cases, so everyone proves them again with their own setup.
"""
import json
import re

FOLDER = ".coldcase/trails"
MAX_CASES = 50


class TrailError(Exception):
    pass


def slug(name):
    text = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not text:
        raise TrailError("a trail's name needs a letter or number")
    return text[:60]


def inside(repo, path):
    """Whether a path really is in the project. Git can hold links to anywhere."""
    try:
        path.resolve().relative_to(repo.root.resolve())
        return True
    except (ValueError, OSError, RuntimeError):
        return False


def read(path):
    """A checked trail. The file comes with the project, so trust nothing in it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        steps = [{"sha": s["sha"], "note": str(s.get("note") or "")} for s in data["cases"]]
        if not all(re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", s["sha"]) for s in steps):
            raise ValueError
        return {"id": path.stem, "name": str(data["name"]), "about": str(data.get("about") or ""),
                "steps": steps[:MAX_CASES]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise TrailError(f"{FOLDER}/{path.name} isn't a valid trail")


def load(repo):
    """Every readable trail in the project."""
    found = []
    for path in sorted((repo.root / FOLDER).glob("*.json")):
        if not inside(repo, path):
            continue
        try:
            found.append(read(path))
        except TrailError:
            continue
    return found


def find(repo, name):
    path = repo.root / FOLDER / f"{slug(name)}.json"
    if not path.is_file() or not inside(repo, path):
        raise TrailError(f"there is no trail called {name}. Run `coldcase trail` to see them.")
    return read(path)


def create(repo, name, cases, about):
    path = repo.root / FOLDER / f"{slug(name)}.json"
    if not inside(repo, path):
        raise TrailError(f"{FOLDER} leads outside the project")
    if path.exists():
        raise TrailError(f"{path} already exists. Delete it first to replace it.")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"name": name, "about": about, "cases": [{"sha": c["sha"], "note": ""} for c in cases]}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def progress(trail, cases):
    """[(note, case number or None, case or None)] for each step."""
    known = {c["sha"]: (int(n), c) for n, c in cases.items()}
    return [(s["note"], *known.get(s["sha"], (None, None))) for s in trail["steps"]]
