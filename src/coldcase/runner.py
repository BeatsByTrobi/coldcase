"""Run pytest against a tree of files and collect per-test outcomes."""
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


class RunError(Exception):
    """pytest could not produce usable results."""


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


def check_pytest(python):
    if subprocess.run([python, "-c", "import pytest"], capture_output=True).returncode:
        raise RunError(f"pytest is not installed for {python}\n"
                       "Use --python to choose the project's own interpreter.")


def run_tests(python, tree, test_files, timeout):
    """Return {test id: "pass" | "fail" | "skip"}."""
    tree = Path(tree)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    # Comes before site-packages, so this tree wins over an installed copy.
    paths = [str(tree / "src"), str(tree), env.get("PYTHONPATH", "")]
    env["PYTHONPATH"] = os.pathsep.join(p for p in paths if p)
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.xml"
        cmd = [python, "-m", "pytest", "-q", "-p", "no:cacheprovider",
               f"--junitxml={report}", *test_files]
        try:
            proc = subprocess.run(cmd, cwd=str(tree), env=env, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RunError("tests timed out")
        # 0 = all passed, 1 = some failed; anything else is a broken run.
        if proc.returncode not in (0, 1) or not report.exists():
            raise RunError("tests could not be collected")
        return parse_report(report)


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
