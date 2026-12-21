"""Find, verify, describe and store cases."""
import ast
import json
import random
import re
import shutil
import tempfile
from pathlib import Path, PurePosixPath

from .runner import RunError

FIX_WORDS = re.compile(
    r"\b(fix(e[sd]|ing)?|bug(s|fix)?|regression|crash(es|ed)?|incorrect(ly)?|wrong(ly)?)\b", re.I)
MAX_SOURCE_FILES = 4
MAX_CHANGED_LINES = 120
PAR_MINUTES = {1: 10, 2: 25, 3: 45}
ACCUSE_BONUS = 20
REDACTED = "█████"
TITLES = ["The {} Affair", "The Mystery of the {}", "The {} Incident", "The Curious Case of the {}"]


JS_FILE = re.compile(r"\.[cm]?[jt]sx?$")
JS_TEST = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$")
JS_SKIP = re.compile(r"^\.|\.config\.|\.stories\.|\.min\.|\.d\.[cm]?ts$|^(Grunt|gulp)file\.")
TEST_FOLDERS = {"test", "tests", "__tests__", "__mocks__", "__snapshots__"}
BUILT_FOLDERS = {"docs", "dist", "build", "coverage", "vendor", "node_modules"}


def language(path):
    return "python" if path.endswith(".py") else "js" if JS_FILE.search(path) else None


def is_test_path(path):
    p = PurePosixPath(path)
    return (bool(TEST_FOLDERS & set(p.parts[:-1])) or p.name == "conftest.py"
            or is_test_module(path))


def is_test_module(path):
    p = PurePosixPath(path)
    if language(path) == "js":
        return bool(JS_TEST.search(p.name)) or (
            "__tests__" in p.parts[:-1] and not JS_SKIP.search(p.name))
    return p.suffix == ".py" and (p.name.startswith("test_") or p.name.endswith("_test.py"))


def is_source(path):
    p = PurePosixPath(path)
    if is_test_path(path) or not language(path):
        return False
    if language(path) == "js":
        return not JS_SKIP.search(p.name) and not BUILT_FOLDERS & set(p.parts[:-1])
    return p.name != "setup.py" and not path.startswith("docs/")


# --- finding -------------------------------------------------------------

def candidates(repo, kinds=("python",)):
    """Commits that look like a small bug fix that came with a test."""
    for sha, parent, message in repo.commits():
        if FIX_WORDS.search(message):
            cand = candidate(repo, sha, parent, message, kinds)
            if cand:
                yield cand


def candidate(repo, sha, parent, message, kinds=("python",)):
    """The commit's code and tests, or None if it can't be a case."""
    changes = repo.changed_files(parent, sha)
    tests = [p for s, p in changes if s != "D" and is_test_module(p)]
    kind = next((k for k in kinds if any(language(p) == k for p in tests)), None)
    tests = [p for p in tests if language(p) == kind]
    source = [p for _, p in changes if is_source(p) and language(p) == kind]
    if not tests or not 1 <= len(source) <= MAX_SOURCE_FILES:
        return None
    # A brand new module is a feature: nobody could guess its name.
    if any(s == "A" and p in source for s, p in changes):
        return None
    return {
        "sha": sha, "parent": parent, "message": message.strip(), "kind": kind,
        "source": source, "test_modules": tests,
        "test_files": [p for s, p in changes if s != "D" and is_test_path(p)],
        "deleted_tests": [p for s, p in changes if s == "D" and is_test_path(p)],
    }


def plant_tests(repo, case, tree):
    """Put the fix's version of the tests into a tree."""
    for path in case["deleted_tests"]:
        (Path(tree) / path).unlink(missing_ok=True)
    repo.export(case["sha"], tree, case["test_files"])


def verify(repo, cand, runner, timeout):
    """Return a full case, or raise RunError saying why it isn't playable."""
    diff = repo.diff(cand["parent"], cand["sha"], cand["source"], 0)
    size = len(re.findall(r"^[+-](?![+-]{2} )", diff, re.M))
    if size > MAX_CHANGED_LINES:
        raise RunError("fix is too large")
    with tempfile.TemporaryDirectory(prefix="coldcase-") as tmp:
        before, after = Path(tmp) / "before", Path(tmp) / "after"
        # Buggy version first: most rejects then cost one test run, not two.
        repo.export(cand["parent"], before)
        plant_tests(repo, cand, before)
        broken = runner.run(before, cand["test_modules"], timeout)
        if "fail" not in broken.values():
            raise RunError("tests don't catch the bug")
        repo.export(cand["sha"], after)
        fixed = runner.run(after, cand["test_modules"], timeout)
    passing = [t for t, r in fixed.items() if r == "pass"]
    targets = sorted(t for t in passing if broken.get(t) == "fail")
    if not passing:
        raise RunError("no tests pass even after the fix")
    if not targets:
        raise RunError("tests don't catch the bug")
    level = 1 + (size > 6) + (size > 25 or len(cand["source"]) > 2)
    case = dict(cand, targets=targets, difficulty=level,
                guards=sorted(t for t in passing if broken.get(t) == "pass"),
                functions=changed_functions(repo, cand), status="new", hints=0, attempts=0)
    case["title"] = make_title(case)
    case["brief"] = make_brief(case)
    case["suspects"] = pick_suspects(repo, case)
    return case


# --- describing ----------------------------------------------------------

def changed_functions(repo, cand):
    """{path: [names]} of functions the fix touched, using the old code."""
    result = {}
    for path in cand["source"]:
        if language(path) == "js":
            names = js_functions(repo.show(cand["parent"], path).splitlines(),
                                 repo.changed_lines(cand["parent"], cand["sha"], path))
            result[path] = names
            continue
        try:
            tree = ast.parse(repo.show(cand["parent"], path))
        except (SyntaxError, ValueError):
            continue
        spans = []

        def walk(node, prefix):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    name = f"{prefix}{child.name}"
                    spans.append((child.lineno, child.end_lineno, name))
                    walk(child, name + ".")
                else:
                    walk(child, prefix)

        walk(tree, "")
        names = []
        for line in sorted(repo.changed_lines(cand["parent"], cand["sha"], path)):
            inside = [s for s in spans if s[0] <= line <= s[1]]
            if inside:
                name = max(inside)[2]  # latest start = innermost
                if name not in names:
                    names.append(name)
        result[path] = names
    return result


JS_FUNCTION = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:"
    r"(?:async\s+)?function\b\s*\*?\s*(\w+)|class\s+(\w+)|"
    r"(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\b\s*)?(?:function\b|\(|\w+\s*=>|<)|"
    r"(?:(?:public|private|protected|static|async|override|get|set)\s+)*[*#]?(\w+)\s*"
    r"(?:<[^>]*>)?\([^;]*\{\s*$)")
JS_WORDS = {"if", "for", "while", "switch", "catch", "with", "function", "return", "else", "do"}


def js_functions(lines, changed):
    """Best guess at the functions around these lines, going by indentation."""
    names = []
    for number in sorted(changed):
        depth = 1e9
        for line in reversed(lines[:number]):
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            if indent >= depth:
                continue
            match = JS_FUNCTION.match(line)
            name = match and next(filter(None, match.groups()), None)
            if name and name not in JS_WORDS:
                if name not in names:
                    names.append(name)
                break
            depth = indent
    return names


def make_title(case):
    test = case["targets"][0].split("::", 1)[-1]
    if case.get("kind") == "js":  # a sentence, after the names of its groups
        parts = re.split(r"[^\w']+", test.split(" > ")[-1])
    else:
        parts = re.split(r"_+|(?<=[a-z])(?=[A-Z])", test.split("::")[-1].split("[")[0])
    words = [w for w in parts if w and w.lower() not in {"test", "tests", "the", "a", "an"}]
    subject = " ".join(w[:1].upper() + w[1:] for w in words[:5]) or "Nameless Test"
    return random.Random(case["sha"]).choice(TITLES).format(subject)


def make_brief(case):
    """The commit subject, minus anything that names the culprit."""
    text = case["message"].splitlines()[0]
    text = re.sub(r"\(?(?:\bgh-|(?:\b(?:issue|pr) )?#)\d+\)?", "", text, flags=re.I)
    text = re.sub(r"^\s*\w+(\([^)]*\))?!?:\s+", "", text)  # "fix(scope): "
    names = {PurePosixPath(p).stem for p in case["source"]}
    for functions in case["functions"].values():
        for name in functions:
            names.update(name.split("."))

    def hide(match):
        token = match.group()
        # Plain words stay: a function called "get" shouldn't censor English.
        codeish = re.search(r"[`_()/]|\w\.\w|[a-z][A-Z]", token)
        return REDACTED if codeish and names & set(re.findall(r"\w+", token)) else token

    text = re.sub(r"`[^`]+`|[\w./]+(?:\(\))?", hide, text)
    return re.sub(r"\s+", " ", text).strip(" .:-") or "No statement on file"


def pick_suspects(repo, case):
    """The real culprits, hidden among up to three neighbouring files."""
    rng = random.Random(case["sha"])
    folders = {PurePosixPath(p).parent for p in case["source"]}
    others = [p for p in repo.files(case["parent"])
              if is_source(p) and language(p) == language(case["source"][0])
              and p not in case["source"]
              and PurePosixPath(p).name not in {"__init__.py", "_version.py"}]
    near = [p for p in others if PurePosixPath(p).parent in folders]
    pool = near if len(near) >= 3 else others
    suspects = case["source"] + rng.sample(pool, min(3, len(pool)))
    return sorted(suspects)


def score(case, minutes):
    late = max(0, minutes - PAR_MINUTES[case["difficulty"]])
    bonus = ACCUSE_BONUS if case.get("accusation") == "right" else 0
    return max(10, 100 - 20 * case["hints"] - min(30, int(late))) + bonus


def accuse(case, name):
    """Record the one accusation a case allows. Returns the accused file."""
    named = [p for i, p in enumerate(case["suspects"], 1)
             if name in (p, str(i)) or PurePosixPath(p).name == name]
    if len(named) != 1:
        raise ValueError("That isn't one of the suspects." if not named
                         else "Several suspects have that name. Use the full path.")
    case["accused"] = named[0]
    case["accusation"] = "right" if named[0] in case["source"] else "wrong"
    return named[0]


# --- storing -------------------------------------------------------------

class Store:
    """Cases live in .git/coldcase/, so the project itself stays clean."""

    def __init__(self, repo):
        self.path = repo.git_dir / "coldcase" / "cases.json"
        self.data = {"python": None, "cases": {}}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    @property
    def cases(self):
        return self.data["cases"]

    def add(self, case):
        number = max(map(int, self.cases), default=0) + 1
        self.cases[str(number)] = case
        self.save()
        return number

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        tmp.replace(self.path)


def check_solution(repo, case, workspace, runner, timeout):
    """Return (still failing targets, tests the player broke).

    Runs on a copy with the original tests restored, so editing the tests
    doesn't close the case.
    """
    with tempfile.TemporaryDirectory(prefix="coldcase-") as tmp:
        tree = Path(tmp) / "tree"
        shutil.copytree(workspace, tree, symlinks=True, ignore=shutil.ignore_patterns(
            ".git", ".venv", "venv", "node_modules", "__pycache__"))
        plant_tests(repo, case, tree)
        results = runner.run(tree, case["test_modules"], timeout)
    return ([t for t in case["targets"] if results.get(t) != "pass"],
            [t for t in case["guards"] if results.get(t) != "pass"])
