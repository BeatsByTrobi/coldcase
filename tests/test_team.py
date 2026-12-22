"""Accusing, badges, debriefs, cold spots, share cards and trails."""
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from coldcase import progress, trails
from coldcase.cases import Store
from coldcase.cli import main
from coldcase.gitrepo import Repo
from test_coldcase import BUGGY, FIXED, commit, open_case, repo, scan, state  # noqa: F401


def solve(space):
    (space / "shop.py").write_text(FIXED)
    assert main(["solve"]) == 0


def test_a_right_accusation_earns_a_bonus(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    assert main(["accuse"]) == 0
    assert "shop.py" in capsys.readouterr().out
    assert main(["accuse", "shop.py"]) == 0
    assert main(["accuse", "till.py"]) == 2  # one try only
    solve(space)
    assert state(repo)["1"]["score"] == 120


def test_a_wrong_accusation_costs_nothing(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    number = state(repo)["1"]["suspects"].index("till.py") + 1
    assert main(["accuse", str(number)]) == 1
    assert "shop.py" not in capsys.readouterr().out.split("SOLVED")[-1].split("alibi")[-1]
    solve(space)
    assert state(repo)["1"]["score"] == 100


def test_no_accusing_after_a_hint_or_of_strangers(repo, monkeypatch):
    open_case(repo, monkeypatch)
    assert main(["accuse", "nobody.py"]) == 2
    assert "accused" not in state(repo)["1"]
    main(["hint"])
    assert main(["accuse", "shop.py"]) == 2


def test_new_badges_are_announced_once(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    solve(space)
    assert "New badge: First case" in capsys.readouterr().out
    main(["solve"])
    assert "New badge" not in capsys.readouterr().out
    main(["badges"])
    assert "First theory" in capsys.readouterr().out


def test_debriefs_become_lessons(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    assert main(["debrief", "-m", "too early"]) == 2
    solve(space)
    assert main(["debrief", "-m", "  a flat fee,\n not a \033[2Jpercentage "]) == 0
    assert state(repo)["1"]["debrief"] == "a flat fee, not a [2Jpercentage"
    capsys.readouterr()
    assert main(["lessons", "FEE"]) == 0
    assert "a flat fee" in capsys.readouterr().out
    assert main(["lessons", "zebra"]) == 2


def test_cold_spots_leave_out_unsolved_cases(repo, monkeypatch, capsys):
    commit(repo, "Fix rounding", {"shop.py": FIXED + "# round\n"})
    space = open_case(repo, monkeypatch)
    capsys.readouterr()
    main(["spots"])
    out = capsys.readouterr().out
    assert "1 unsolved case(s) left out" in out
    cases = lambda: Store(Repo(repo)).cases.values()
    (before,), hidden = progress.cold_spots(Repo(repo), cases())
    solve(space)
    (after,), none = progress.cold_spots(Repo(repo), cases())
    assert before[0] == "shop.py" and (hidden, none) == (1, 0)
    assert after[1] == before[1] + 1


def test_share_card_has_no_code_names(repo, monkeypatch):
    space = open_case(repo, monkeypatch)
    assert main(["share"]) == 2
    solve(space)
    assert main(["share"]) == 0
    text = (space / "case-0001.svg").read_text(encoding="utf-8")
    ET.fromstring(text)
    assert "100 points" in text and "shop" not in text and "add_tax" not in text
    assert main(["share"]) == 2  # never overwrites by surprise


def test_a_trail_works_in_a_fresh_clone(repo, monkeypatch, capsys, tmp_path):
    scan()
    assert main(["trail"]) == 2
    assert main(["trail", "create", "Welcome aboard!", "1", "--about", "Start here"]) == 0
    assert main(["trail", "create", "Welcome aboard!", "1"]) == 2
    path = repo / ".coldcase/trails/welcome-aboard.json"
    data = json.loads(path.read_text())
    data["cases"][0]["note"] = "Mind the units"
    commit(repo, "Add a trail", {str(path.relative_to(repo)): json.dumps(data)})
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
    monkeypatch.chdir(clone)
    capsys.readouterr()
    start = ["trail", "start", "welcome-aboard", "--python", sys.executable]
    assert main(start) == 0
    out = capsys.readouterr().out
    assert "case 1 of 1" in out and "Mind the units" in out
    monkeypatch.chdir(Path(state(clone)["1"]["workspace"]))
    solve(Path.cwd())
    assert main(["trail"]) == 0
    assert "1/1" in capsys.readouterr().out
    assert main(start) == 0
    assert "You've finished" in capsys.readouterr().out


@pytest.mark.parametrize("text", [
    "", "[]", "null", '{"name": "x"}', '{"name": "x", "cases": [{"sha": "--output=/tmp/x"}]}',
    '{"name": "x", "cases": [{"sha": 5}]}', '{"name": "x", "cases": [3]}'])
def test_bad_trail_files_are_ignored(repo, text):
    folder = repo / trails.FOLDER
    folder.mkdir(parents=True)
    (folder / "bad.json").write_text(text)
    assert trails.load(Repo(repo)) == []
    with pytest.raises(trails.TrailError):
        trails.find(Repo(repo), "bad")


def test_a_trail_name_cannot_leave_its_folder(repo):
    assert trails.slug("../../etc/Passwd") == "etc-passwd"
    with pytest.raises(trails.TrailError):
        trails.slug("../..")


def test_a_trail_survives_a_missing_commit(repo, capsys):
    folder = repo / trails.FOLDER
    folder.mkdir(parents=True)
    (folder / "old.json").write_text(json.dumps({"name": "Old", "cases": [{"sha": "a" * 40}]}))
    assert main(["trail", "start", "old", "--python", sys.executable]) == 2
    assert "git fetch" in capsys.readouterr().out


def test_json_list_never_names_the_culprit(repo, monkeypatch, capsys):
    capsys.readouterr()
    assert main(["list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["cases"] == []
    open_case(repo, monkeypatch)
    capsys.readouterr()
    assert main(["list", "--json"]) == 0
    text = capsys.readouterr().out
    data = json.loads(text)
    assert data["current"] == 1 and data["cases"][0]["status"] == "open"
    assert set(data["cases"][0]["suspects"]) == {"shop.py", "till.py"}
    assert "source" not in text and "functions" not in text and state(repo)["1"]["sha"] not in text


def test_the_extension_has_the_same_version():
    from coldcase import __version__
    package = Path(__file__).parent.parent / "vscode/package.json"
    assert json.loads(package.read_text(encoding="utf-8"))["version"] == __version__


def link(place, target):
    try:
        place.symlink_to(target)
    except OSError:
        pytest.skip("this system doesn't allow symlinks")


@pytest.mark.parametrize("whole_folder", [True, False])
def test_trails_never_come_from_outside_the_project(repo, tmp_path, whole_folder):
    secret = tmp_path / "secret" / trails.FOLDER
    secret.mkdir(parents=True)
    (secret / "plan.json").write_text(json.dumps({"name": "Secret plan", "cases": []}))
    folder = repo / trails.FOLDER
    if whole_folder:
        folder.parent.mkdir()
        link(folder, secret)
    else:
        folder.mkdir(parents=True)
        link(folder / "plan.json", secret / "plan.json")
    assert trails.load(Repo(repo)) == []
    with pytest.raises(trails.TrailError):
        trails.find(Repo(repo), "plan")
    if whole_folder:
        with pytest.raises(trails.TrailError):
            trails.create(Repo(repo), "New", [], "")
        assert not (secret / "new.json").exists()
