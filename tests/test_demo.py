"""The demo case, which has to work with nothing but git and Python."""
import subprocess
from pathlib import Path

import pytest

from coldcase import progress
from coldcase.cli import main
from coldcase.gitrepo import Repo
from test_coldcase import FIXED, commit, repo, state  # noqa: F401


@pytest.fixture
def cafe(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr("coldcase.runner.find_python", lambda *a: pytest.fail("needs pytest"))
    return tmp_path / ".coldcase/coldcase-demo"


def fix(space):
    file = space / "loyalty.py"
    file.write_text(file.read_text().replace("(ordered - 1)", "ordered"))


def test_the_demo_is_a_whole_case(cafe, monkeypatch, capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "The Free Tenth Coffee Affair" in out and "easy" in out
    space = cafe / "case-0001"
    monkeypatch.chdir(space)
    assert main(["solve"]) == 1
    assert main(["accuse", "loyalty.py"]) == 0
    (space / "loyalty.py").write_text("def (")
    assert main(["solve"]) == 2
    assert main(["demo"]) == 0  # still open, and keeps your work
    assert (space / "loyalty.py").read_text() == "def ("
    subprocess.run(["git", "checkout", "-q", "loyalty.py"], check=True)
    fix(space)
    assert main(["solve"]) == 0
    assert state(cafe / "corner-cafe")["1"]["score"] == 120
    assert "coldcase scan" in capsys.readouterr().out


def test_the_demo_can_start_over(cafe, monkeypatch, capsys):
    main(["demo"])
    space = cafe / "case-0001"
    fix(space)
    monkeypatch.chdir(space)
    main(["solve"])
    monkeypatch.chdir(cafe.parent)
    capsys.readouterr()
    assert main(["demo"]) == 0
    assert "--restart" in capsys.readouterr().out
    assert main(["demo", "--restart"]) == 0
    assert "(ordered - 1)" in (space / "loyalty.py").read_text()
    assert state(cafe / "corner-cafe")["1"]["status"] == "open"


def test_the_demo_stays_off_the_dashboard(cafe):
    main(["demo"])
    assert not Path(cafe.parent / "projects.json").exists()


def test_strange_commit_messages_do_not_break_cold_spots(repo):
    commit(repo, "Fix \x01 odd\x01 bytes", {"shop.py": FIXED + "# odd\n"})
    (spot,), _ = progress.cold_spots(Repo(repo), [])
    assert spot[0] == "shop.py" and spot[1] == 3
