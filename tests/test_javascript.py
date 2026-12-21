"""JavaScript and TypeScript cases, played with the real Jest and Vitest.

Set COLDCASE_JS to a folder holding jest/ and vitest/, each with a package.json
and node_modules, to run the slower tests here. CI does.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from coldcase.cases import is_source, is_test_path, js_functions
from coldcase.cli import main
from coldcase.runner import Node, RunError, link_modules
from test_coldcase import commit, repo, scan, state  # noqa: F401

TOOLS = os.environ.get("COLDCASE_JS")
real = pytest.mark.skipif(not TOOLS, reason="COLDCASE_JS is not set")

BUGGY = "function addTax(price{type}) {{\n  return price + 20;\n}}\n\n" \
        "const half = (x{type}) => {{\n  return x / 2;\n}};\n\n"
CASES = {
    "jest": (".js", "", "module.exports = {{ addTax, half }};\n",
             "const {{ addTax, half }} = require('./shop');\n"),
    "vitest": (".ts", ": number", "export {{ addTax, half }};\n",
               "import {{ expect, describe, test }} from 'vitest';\n"
               "import {{ addTax, half }} from './shop';\n"),
}
OLD_TEST = "test('halves', () => {{ expect(half(4)).toBe(2); }});\n"
NEW_TEST = OLD_TEST + "describe('addTax', () => {{\n  test('charges a percentage, not a fee', " \
                      "() => {{ expect(addTax(200)).toBe(240); }});\n}});\n"


@pytest.fixture(params=sorted(CASES))
def shop(request, tmp_path, monkeypatch):
    ext, kind, ending, top = CASES[request.param]
    buggy = (BUGGY + ending).format(type=kind)
    fixed = buggy.replace("price + 20", "price * 1.2")
    root = tmp_path / "js-shop"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    commit(root, "Initial", {
        "shop" + ext: buggy, "till" + ext: "", ".gitignore": "node_modules\n",
        "package.json": json.dumps({"devDependencies": {request.param: "*"}}),
        "shop.test" + ext: (top + OLD_TEST).format()})
    commit(root, "fix: wrong total from addTax()",
           {"shop" + ext: fixed, "shop.test" + ext: (top + NEW_TEST).format()})
    link_modules(Path(TOOLS) / request.param, root)
    monkeypatch.chdir(root)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    return root, "shop" + ext, fixed


@real
def test_a_whole_case(shop, monkeypatch, capsys):
    root, name, fixed = shop
    assert main(["scan"]) == 0
    case = state(root)["1"]
    assert case["kind"] == "js" and case["source"] == [name]
    assert [t.split("::")[1] for t in case["targets"]] == [
        "addTax > charges a percentage, not a fee"]
    assert [t.split("::")[1] for t in case["guards"]] == ["halves"]
    assert case["functions"] == {name: ["addTax"]}
    assert "Charges Percentage" in case["title"] and "addTax" not in case["brief"]
    main(["open"])
    space = Path(state(root)["1"]["workspace"])
    monkeypatch.chdir(space)
    status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, check=True)
    assert (space / "node_modules").exists() and status.stdout == b""
    assert main(["solve"]) == 1
    (space / name).write_text("export const ((")
    assert main(["solve"]) == 2
    (space / name).write_text(fixed)
    assert main(["solve"]) == 0
    monkeypatch.chdir(root)
    main(["open", "1", "--restart"])  # must not follow the link and empty node_modules
    assert (Path(TOOLS) / name.replace("shop.js", "jest").replace("shop.ts", "vitest")
            / "node_modules").joinpath(".package-lock.json").exists()


@real
def test_a_hanging_test_is_stopped(shop):
    root, name, _ = shop
    (root / name.replace("shop", "shop.test")).write_text("while (true) {}\n")
    runner = Node(root)
    runner.check()
    started = time.monotonic()
    with pytest.raises(RunError, match="timed out"):
        runner.run(root, [name.replace("shop", "shop.test")], 4)
    assert time.monotonic() - started < 15


def test_missing_tools_are_explained(repo, capsys, monkeypatch):
    commit(repo, "x", {"package.json": "{}"})
    assert scan() == 0  # a Python project with a package.json still works
    empty = repo.parent / "empty"
    empty.mkdir()
    with pytest.raises(RunError):
        Node(empty).check()


@pytest.mark.parametrize("path,test,source", [
    ("src/cart.ts", False, True), ("src/cart.test.tsx", True, False), ("a.spec.mjs", True, False),
    ("src/__tests__/cart.js", True, False), ("src/__snapshots__/a.snap", True, False),
    ("jest.config.js", False, False), (".eslintrc.js", False, False), ("dist/a.js", False, False),
    ("types/a.d.ts", False, False), ("src/contest.js", False, True), ("a.json", False, False)])
def test_js_path_kinds(path, test, source):
    assert (is_test_path(path), is_source(path)) == (test, source)


def test_js_functions_go_by_indentation():
    lines = """\
const RATE = 1;
export class Cart {
  static async total(items: Item[]): Promise<number> {
    if (items.length) {
      return 1;
    }
  }
}
export const sum = async (a) => {
  return a;
};
export default function main() {
  sum();
}""".splitlines()
    assert js_functions(lines, {1}) == []
    assert js_functions(lines, {5}) == ["total"]
    assert js_functions(lines, {10}) == ["sum"]
    assert js_functions(lines, {13, 14}) == ["main"]
