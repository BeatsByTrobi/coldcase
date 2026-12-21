import json
import subprocess
import sys
from pathlib import Path

import pytest

from coldcase.cases import is_source, is_test_path, make_brief, score
from coldcase import ui
from coldcase.cli import main

BUGGY = "def add_tax(price):\n    return price + 20\n\n\ndef half(x):\n    return x / 2\n"
FIXED = BUGGY.replace("price + 20", "price * 1.2")
OLD_TEST = "from shop import half\n\n\ndef test_half():\n    assert half(4) == 2\n"
NEW_TEST = (OLD_TEST.replace("import half", "import add_tax, half")
            + "\n\ndef test_tax_is_percentage():\n    assert add_tax(200) == 240\n")


def commit(repo, message, files):
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("add", "-A")
    run("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
        "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "shop-project"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    commit(root, "Initial", {"shop.py": BUGGY, "till.py": "", "tests/test_shop.py": OLD_TEST,
                             # tests must survive export-ignore
                             ".gitattributes": "tests export-ignore\n"})
    commit(root, "fix: wrong total from add_tax() (#12)\n\nIt added 20 instead of 20%.",
           {"shop.py": FIXED, "tests/test_shop.py": NEW_TEST})
    commit(root, "Fix comment", {"shop.py": FIXED + "# hi\n",
                                 "tests/test_shop.py": NEW_TEST + "# hi\n"})
    monkeypatch.chdir(root)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    return root


def scan():
    return main(["scan", "--python", sys.executable])


def state(repo):
    return json.loads((repo / ".git/coldcase/cases.json").read_text())["cases"]


def open_case(repo, monkeypatch):
    assert scan() == 0
    assert main(["open"]) == 0
    space = Path(state(repo)["1"]["workspace"])
    monkeypatch.chdir(space)
    return space


def test_scan_keeps_only_provable_bugs(repo, capsys):
    assert scan() == 0
    out = capsys.readouterr().out
    assert "1 skipped: tests don't catch the bug" in out
    (case,) = state(repo).values()
    assert case["source"] == ["shop.py"]
    assert [t.split("::")[-1] for t in case["targets"]] == ["test_tax_is_percentage"]
    assert [t.split("::")[-1] for t in case["guards"]] == ["test_half"]
    assert case["functions"] == {"shop.py": ["add_tax"]}
    status = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True)
    assert status.stdout == b""


def test_rescan_does_not_duplicate(repo):
    scan()
    assert scan() == 1
    assert len(state(repo)) == 1


def test_workspace_hides_the_answer(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    assert (space / "shop.py").read_text() == BUGGY
    log = subprocess.run(["git", "log", "--format=%s"], cwd=space, capture_output=True, text=True)
    assert log.stdout.strip() == "Scene of the crime"
    out = capsys.readouterr().out
    assert "add_tax" not in out and "#12" not in out


def test_solving(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    assert main(["solve"]) == 1
    (space / "shop.py").write_text(FIXED)
    assert main(["solve"]) == 0
    assert "CASE CLOSED" in capsys.readouterr().out
    case = state(repo)["1"]
    assert (case["status"], case["score"], case["attempts"]) == ("solved", 100, 2)


def test_editing_tests_does_not_count(repo, monkeypatch):
    space = open_case(repo, monkeypatch)
    (space / "tests/test_shop.py").write_text("def test_tax_is_percentage(): pass\n")
    assert main(["solve"]) == 1


def test_breaking_other_tests_does_not_count(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    (space / "shop.py").write_text(FIXED.replace("x / 2", "x"))
    assert main(["solve"]) == 1
    out = capsys.readouterr().out
    assert "You broke:" in out and "test_half" in out


def test_syntax_error_is_reported(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    (space / "shop.py").write_text("def (")
    assert main(["solve"]) == 2
    assert "syntax error" in capsys.readouterr().err


def test_hints_escalate_and_cost_points(repo, monkeypatch, capsys):
    space = open_case(repo, monkeypatch)
    for expected in ("shop.py", "add_tax", "instead of 20%"):
        capsys.readouterr()
        main(["hint"])
        assert expected in capsys.readouterr().out
    main(["hint"])
    (space / "shop.py").write_text(FIXED)
    main(["solve"])
    assert state(repo)["1"]["score"] == 40


def test_reveal_needs_confirmation(repo, monkeypatch, capsys):
    open_case(repo, monkeypatch)
    assert main(["reveal"]) == 2
    assert main(["reveal", "--yes"]) == 0
    assert "price * 1.2" in capsys.readouterr().out
    assert state(repo)["1"]["status"] == "revealed"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows reports closed pipes differently")
def test_closed_pipe_is_quiet(repo):
    scan()
    proc = subprocess.Popen([sys.executable, "-m", "coldcase", "list"], cwd=repo,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    proc.stdout.close()
    assert proc.stderr.read() == b""
    assert proc.wait() == 141


def test_reopen_keeps_work_unless_restarted(repo, monkeypatch):
    space = open_case(repo, monkeypatch)
    (space / "shop.py").write_text("mine")
    monkeypatch.chdir(repo)
    main(["open", "1"])
    assert (space / "shop.py").read_text() == "mine"
    main(["open", "1", "--restart"])
    assert (space / "shop.py").read_text() == BUGGY


def test_never_overwrites_a_strangers_folder(repo, tmp_path):
    scan()
    folder = tmp_path / "x" / "case-0001"
    folder.mkdir(parents=True)
    (folder / "precious").write_text("x")
    assert main(["open", "--dir", str(tmp_path / "x"), "--restart"]) == 2
    assert (folder / "precious").exists()


def test_brief_redacts_code_names_not_english():
    case = {"message": "Fix `Cart.get` so we get None from parse_total (#3)",
            "source": ["a/cart.py"], "functions": {"a/cart.py": ["Cart.get", "parse_total"]}}
    assert make_brief(case) == "Fix █████ so we get None from █████"


@pytest.mark.parametrize("path,test,source", [
    ("tests/helpers.py", True, False), ("pkg/test_x.py", True, False),
    ("pkg/contest.py", False, True), ("setup.py", False, False), ("README.md", False, False)])
def test_path_kinds(path, test, source):
    assert (is_test_path(path), is_source(path)) == (test, source)


def test_score_has_a_floor():
    case = {"difficulty": 1, "hints": 3}
    assert score(case, 5) == 40
    assert score(case, 9999) == 10


def test_home_screen(capsys):
    assert main([]) == 0
    assert "coldcase scan" in capsys.readouterr().out


def test_piped_output_has_no_colour(repo, capsys):
    scan()
    main(["list"])
    main(["open"])
    assert "\033" not in capsys.readouterr().out


def test_boxes_line_up(capsys, monkeypatch):
    monkeypatch.setitem(ui._color, "out", True)
    ui.box("T" * 200, [ui.paint("red", "red"), ui.shorten("\u6f22" * 100, ui.width() - 4)])
    lines = capsys.readouterr().out.splitlines()
    assert {ui.measure(line) for line in lines} == {ui.width()}


def test_commit_text_cannot_control_the_terminal():
    assert ui.clean("a\033[2Jb\x07") == "a[2Jb"
