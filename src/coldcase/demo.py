"""A tiny project with one fixed bug, for a first case without any setup.

It is a real git project that goes through the same steps as any other. Its tests
use unittest, so nobody needs pytest to play it.
"""
import shutil
import tempfile
from pathlib import Path

from .cases import candidate, verify
from .gitrepo import Repo, git
from .runner import Demo

MENU = '''"""What's on the board behind the counter."""

PRICES = {"espresso": 2.5, "flat white": 3.5, "mocha": 4.0}


def price(drink):
    return PRICES[drink.lower()]
'''

OPENING = '''"""When the door is open."""

HOURS = {"weekday": (7, 18), "weekend": (9, 16)}


def is_open(day, hour):
    start, end = HOURS[day]
    return start <= hour < end
'''

LOYALTY = '''"""The stamp card. Every tenth coffee is free."""

CARD_SIZE = 10


def free_coffees(ordered):
    return {} // CARD_SIZE
'''

TILL = '''"""Adds up the bill."""
from loyalty import free_coffees
from menu import price


def bill(drink, count):
    paid = count - free_coffees(count)
    return paid * price(drink)
'''

TESTS = '''import unittest

from opening import is_open
from till import bill


class CafeTest(unittest.TestCase):
    def test_one_coffee(self):
        self.assertEqual(bill("Flat white", 1), 3.5)

    def test_closed_at_night(self):
        self.assertFalse(is_open("weekday", 23))
'''

NEW_TEST = '''
    def test_free_tenth_coffee(self):
        self.assertEqual(bill("Espresso", 10), 22.5)
'''

MESSAGE = """Fix wrong bill for the tenth coffee

The stamp card counted one coffee too few, so regulars had to order an
eleventh before free_coffees() gave them their free one."""


def commit(root, message, files, when):
    for name, text in files.items():
        with open(root / name, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
    git("-c", "core.autocrlf=false", "add", "-A", "-f", cwd=root)
    # Fixed names and dates, so that everyone gets the same case.
    who = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
           for key, value in (("NAME", "The Corner Cafe"), ("EMAIL", "cafe@localhost"),
                              ("DATE", f"{when} +0000"))}
    git("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
        "commit", "-q", "-m", message, cwd=root, env=who)


def project(folder):
    """The demo's git project, made the first time."""
    place = Path(folder) / "corner-cafe"
    if not (place / ".git").exists():
        place.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=place.parent) as tmp:
            root = Path(tmp) / place.name
            root.mkdir()
            git("init", "-q", cwd=root)
            commit(root, "Open the cafe", {
                "menu.py": MENU, "opening.py": OPENING, "till.py": TILL, "test_cafe.py": TESTS,
                "loyalty.py": LOYALTY.format("(ordered - 1)")}, 1700000000)
            commit(root, MESSAGE, {"loyalty.py": LOYALTY.format("ordered"),
                                   "test_cafe.py": TESTS + NEW_TEST}, 1700600000)
            shutil.move(str(root), str(place))
    return Repo(place)


def make_case(repo, timeout=60):
    """The demo's case, proven like any other."""
    cand = candidate(repo, *repo.commit("HEAD"))
    return verify(repo, dict(cand, kind="demo"), Demo(), timeout)


def home():
    return Path.home() / ".coldcase" / "coldcase-demo"
