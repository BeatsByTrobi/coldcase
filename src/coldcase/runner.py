"""Run a project's tests against a tree of files and collect per-test outcomes.

Python projects use pytest. JavaScript and TypeScript projects use the Jest or
Vitest that is installed in their node_modules.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


class RunError(Exception):
    """The tests could not produce usable results."""


def find_python(repo_root, override=None):
    """The interpreter that has the project's dependencies installed."""
    if override:
        path = Path(override).expanduser()
        if not path.exists():
            raise RunError(f"no such interpreter: {override}")
        return os.path.abspath(path)  # not resolve(): that would leave the venv
    sub = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    homes = [Path(repo_root) / ".venv", Path(repo_root) / "venv"]
    if os.environ.get("VIRTUAL_ENV"):
        homes.insert(0, Path(os.environ["VIRTUAL_ENV"]))
    for home in homes:
        if (home / sub).exists():
            return os.path.abspath(home / sub)
    return sys.executable


def execute(cmd, tree, env, timeout):
    """Run a test command and return its exit code, leaving no process behind."""
    group = {} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(cmd, cwd=str(tree), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **group)
    try:
        return proc.wait(timeout)
    except BaseException as err:
        # Test runners start helpers, so stop the whole family.
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        proc.wait()
        if isinstance(err, subprocess.TimeoutExpired):
            raise RunError("tests timed out")
        raise


class Pytest:
    kind = "python"

    def __init__(self, python):
        self.python = python

    def check(self):
        found = subprocess.run([self.python, "-c", "import pytest"], capture_output=True)
        if found.returncode:
            raise RunError(f"pytest is not installed for {self.python}\n"
                           "Use --python to choose the project's own interpreter.")

    def run(self, tree, test_files, timeout):
        """Return {test id: "pass" | "fail" | "skip"}."""
        tree = Path(tree)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        # Comes before site-packages, so this tree wins over an installed copy.
        paths = [str(tree / "src"), str(tree), env.get("PYTHONPATH", "")]
        env["PYTHONPATH"] = os.pathsep.join(p for p in paths if p)
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.xml"
            cmd = [self.python, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                   f"--junitxml={report}", *test_files]
            # 0 = all passed, 1 = some failed; anything else is a broken run.
            if execute(cmd, tree, env, timeout) not in (0, 1) or not report.exists():
                raise RunError("tests could not be collected")
            return parse_report(report)


class Demo:
    """Runs the demo's unittest tests, which need nothing but Python itself."""
    kind = "demo"
    SCRIPT = """
import importlib, json, os, sys, unittest
sys.path.insert(0, os.getcwd())
results = {}
class Result(unittest.TestResult):
    def startTest(self, test):
        super().startTest(test)
        self.failed = len(self.failures) + len(self.errors)
    def stopTest(self, test):
        failed = len(self.failures) + len(self.errors) > self.failed
        module, _, name = test.id().split(".")
        results[module + "::" + name] = "fail" if failed else "pass"
for name in sys.argv[2:]:
    module = importlib.import_module(name[:-3])
    unittest.defaultTestLoader.loadTestsFromModule(module).run(Result())
with open(sys.argv[1], "w") as file:
    json.dump(results, file)
"""

    def check(self):
        pass

    def run(self, tree, test_files, timeout):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            cmd = [sys.executable, "-c", self.SCRIPT, str(report), *test_files]
            if execute(cmd, tree, env, timeout) or not report.exists():
                raise RunError("tests could not be collected")
            return json.loads(report.read_text(encoding="utf-8"))


class Node:
    kind = "js"
    SCRIPTS = {"vitest": "vitest/vitest.mjs", "jest": "jest/bin/jest.js"}

    def __init__(self, root):
        self.modules = Path(root) / "node_modules"
        self.root = Path(root)

    def check(self):
        self.node = shutil.which("node")
        if not self.node:
            raise RunError("Node.js is not installed")
        try:
            package = json.loads((self.root / "package.json").read_text(encoding="utf-8"))
            wanted = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
        except (OSError, ValueError, TypeError, AttributeError):
            wanted = {}
        installed = [t for t, script in self.SCRIPTS.items() if (self.modules / script).exists()]
        if not installed:
            raise RunError("Jest or Vitest is not installed in this project's node_modules\n"
                           "Install the project's dependencies first, for example with npm install.")
        self.tool = next((t for t in installed if t in wanted), installed[0])

    def run(self, tree, test_files, timeout):
        """Return {test id: "pass" | "fail" | "skip"}."""
        tree = Path(tree).resolve()
        link_modules(self.root, tree)
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp).resolve() / "report.json"
            script = str(self.modules / self.SCRIPTS[self.tool])
            if self.tool == "jest":
                cmd = [self.node, script, "--ci", "--json", f"--outputFile={report}",
                       "--coverage=false", "--runTestsByPath", *test_files]
            else:
                cmd = [self.node, script, "run", "--reporter=json", f"--outputFile={report}",
                       "--coverage.enabled=false", *test_files]
            env = dict(os.environ, CI="1", NO_COLOR="1")
            if execute(cmd, tree, env, timeout) not in (0, 1) or not report.exists():
                raise RunError("tests could not be collected")
            return parse_json(report, tree, test_files)


def link_modules(root, tree):
    """Share the project's installed packages with another copy of its files."""
    source, place = Path(root) / "node_modules", Path(tree) / "node_modules"
    if not source.is_dir() or os.path.lexists(place):
        return
    if os.name == "nt":
        import _winapi  # unlike a symlink, a junction needs no special rights
        _winapi.CreateJunction(str(source.resolve()), str(place))
    else:
        place.symlink_to(source.resolve(), target_is_directory=True)


def find_runner(kind, root, python=None, saved=None):
    """The runner for one kind of case, checked and ready to use."""
    if kind == "demo":
        return Demo()
    runner = Node(root) if kind == "js" else Pytest(find_python(root, python or saved))
    runner.check()
    return runner


def find_runners(root, python=None, saved=None):
    """{kind: runner} for everything that this project can run."""
    found, problems = {}, []
    kinds = ["python", *(["js"] if (Path(root) / "package.json").exists() else [])]
    for kind in kinds:
        try:
            found[kind] = find_runner(kind, root, python, saved)
        except RunError as err:
            if python and kind == "python":
                raise  # asked for by name
            problems.append(str(err))
    if not found:
        raise RunError("\n".join(reversed(problems)))
    return found


def parse_json(path, tree, test_files):
    """The report format that Jest and Vitest share."""
    results = {}
    for suite in json.loads(path.read_text(encoding="utf-8"))["testResults"]:
        name = Path(os.path.relpath(os.path.realpath(suite["name"]), tree)).as_posix()
        if name not in test_files:
            continue  # Vitest matches loosely
        tests = suite["assertionResults"]
        if not tests and suite.get("status") == "failed":
            raise RunError("tests could not be collected")
        for test in tests:
            key = f"{name}::" + " > ".join([*test["ancestorTitles"], test["title"]])
            outcome = {"passed": "pass", "failed": "fail"}.get(test["status"], "skip")
            if results.get(key) != "fail":
                results[key] = outcome
    return results


def parse_report(path):
    results = {}
    for case in ET.parse(path).iter("testcase"):
        name = "::".join(p for p in (case.get("classname"), case.get("name")) if p)
        if case.find("failure") is not None or case.find("error") is not None:
            outcome = "fail"
        elif case.find("skipped") is not None:
            outcome = "skip"
        else:
            outcome = "pass"
        # A test can be reported twice (call and teardown); failure wins.
        if results.get(name) != "fail":
            results[name] = outcome
    return results
