"""The coldcase command."""
import argparse
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from . import __version__
from .cases import PAR_MINUTES, Store, candidates, check_solution, plant_tests, score, verify
from .gitrepo import GitError, Repo, init_workspace
from .runner import RunError, check_pytest, find_python

MARKER = "coldcase.json"  # inside the workspace's .git


class UserError(Exception):
    pass


def paint(code, text):
    if sys.stdout.isatty() and not os.environ.get("NO_COLOR"):
        return f"\033[{code}m{text}\033[0m"
    return text


def bold(text):
    return paint("1", text)


def stars(case):
    return "★" * case["difficulty"] + "☆" * (3 - case["difficulty"])


def context():
    """Return (repo, store, current case number or None)."""
    repo = Repo(Path.cwd())
    marker = repo.git_dir / MARKER
    number = None
    if marker.exists():
        link = json.loads(marker.read_text(encoding="utf-8"))
        number = link["case"]
        if not Path(link["repo"]).exists():
            raise UserError(f"The original repo is gone: {link['repo']}")
        repo = Repo(link["repo"])
    return repo, Store(repo), number


def get_case(store, number):
    case = store.cases.get(str(number))
    if case is None:
        raise UserError(f"No case #{number}. Run `coldcase list` to see the files.")
    return case


def active_case(store, number, current):
    number = number or current
    if number is None:
        opened = [n for n, c in store.cases.items() if c["status"] == "open"]
        if len(opened) != 1:
            raise UserError("Which case? Give a number, or run this inside the case folder.")
        number = opened[0]
    case = get_case(store, number)
    if case["status"] == "new":
        raise UserError(f"Case #{number} isn't open yet. Run `coldcase open {number}`.")
    return int(number), case


def cmd_scan(args):
    repo, store, current = context()
    if current:
        raise UserError("You're inside a case. Run scan from the original project.")
    python = find_python(repo.root, args.python or store.data["python"])
    check_pytest(python)
    known = {c["sha"] for c in store.cases.values()}
    found, checked, rejected = 0, 0, Counter()
    print(f"Searching the archives of {repo.root.name}...")
    for cand in candidates(repo):
        if found >= args.limit or checked >= args.max_checks:
            break
        if cand["sha"] in known:
            continue
        checked += 1
        try:
            case = verify(repo, cand, python, args.timeout)
        except (RunError, GitError) as err:
            rejected[str(err)] += 1
            if args.verbose:
                print(f"  skipped {cand['sha'][:9]}: {err}")
            continue
        found += 1
        store.data["python"] = python
        number = store.add(case)
        print(f"  #{number:04d} {stars(case)} {case['title']}")
    print(f"\n{found} new case(s) from {checked} suspicious commit(s).")
    for reason, count in rejected.most_common():
        print(f"  {count} skipped: {reason}")
    if found:
        print("Run `coldcase open` to start.")
    elif not checked:
        print("No new small fix commits that also changed a pytest file.")
    return 0 if found else 1


def cmd_list(args):
    _, store, _ = context()
    if not store.cases:
        raise UserError("No cases on file. Run `coldcase scan` first.")
    total = 0
    for number, case in store.cases.items():
        status = case["status"]
        if status == "solved":
            total += case["score"]
            status = f"solved, {case['score']} points"
        print(f"#{int(number):04d} {stars(case)} {case['title']}  [{status}]")
    print(f"\nTotal: {total} points")
    return 0


def remove_tree(path):
    # Git marks its objects read-only, which stops Windows from deleting them.
    for folder, _, files in os.walk(path / ".git"):
        for name in files:
            os.chmod(os.path.join(folder, name), 0o600)
    shutil.rmtree(path)


def cmd_open(args):
    repo, store, _ = context()
    number = args.case
    if number is None:
        fresh = [(c["difficulty"], int(n)) for n, c in store.cases.items() if c["status"] == "new"]
        if not fresh:
            raise UserError("No unopened cases. Run `coldcase scan` to look for more.")
        number = min(fresh)[1]
    case = get_case(store, number)
    root = Path(args.dir) if args.dir else Path.home() / ".coldcase" / repo.root.name
    space = Path(case.get("workspace") or root.expanduser().absolute() / f"case-{number:04d}")
    if space.exists():
        ours = (space / ".git" / MARKER).exists()
        if args.restart and ours:
            remove_tree(space)
        elif ours and case.get("workspace"):
            print("This case is already open. Use --restart to throw away your changes.\n")
            show_case(number, case)
            return 0
        else:
            raise UserError(f"{space} already exists. Choose another place with --dir.")
    repo.export(case["parent"], space)
    plant_tests(repo, case, space)
    init_workspace(space)
    (space / ".git" / MARKER).write_text(
        json.dumps({"repo": str(repo.root), "case": number}), encoding="utf-8")
    case["workspace"] = str(space)
    if case["status"] == "new":  # restarting keeps the clock and the hints
        case.update(status="open", opened_at=time.time())
    store.save()
    show_case(number, case)
    return 0


def show_case(number, case):
    print(bold(f'CASE #{number:04d}: "{case["title"]}"'))
    print(f"Reported:   {case['brief']}")
    print(f"Evidence:   {len(case['targets'])} failing test(s)")
    for test in case["targets"][:5]:
        print(f"              {test}")
    if len(case["targets"]) > 5:
        print(f"              ...and {len(case['targets']) - 5} more")
    print("Suspects:   " + "\n            ".join(case["suspects"]))
    print(f"Difficulty: {stars(case)}  (par {PAR_MINUTES[case['difficulty']]} min)")
    print(f"\nThe scene:  {case['workspace']}")
    print(f"Tests in:   {' '.join(case['test_modules'])}")
    print("\nFix the bug there, then run `coldcase solve` in that folder.")
    print("Stuck? `coldcase hint` costs 20 points.")


def cmd_hint(args):
    _, store, current = context()
    number, case = active_case(store, args.case, current)
    functions = [f"{p}: {', '.join(names) or 'top level of the file'}"
                 for p, names in case["functions"].items()]
    hints = [
        ("The culprit is hiding in", case["source"]),
        ("Look closely at", functions or case["source"]),
        ("The original detective's notes", case["message"].splitlines()),
    ]
    if case["status"] == "open" and case["hints"] < len(hints):
        case["hints"] += 1
        store.save()
    for i, (label, lines) in enumerate(hints[:case["hints"]], 1):
        print(bold(f"Hint {i}: {label}"))
        for line in lines:
            print(f"  {line}")
    left = len(hints) - case["hints"]
    print(f"\n{left} hint(s) left." if left else
          "\nNo hints left. `coldcase reveal` shows the original fix.")
    return 0


def cmd_solve(args):
    repo, store, current = context()
    number, case = active_case(store, args.case, current)
    if not Path(case["workspace"]).exists():
        raise UserError(f"The case folder is gone. Run `coldcase open {number} --restart`.")
    minutes = (time.time() - case["opened_at"]) / 60
    python = find_python(repo.root, args.python or store.data["python"])
    print("Checking your theory against the evidence...")
    try:
        failing, broken = check_solution(repo, case, case["workspace"], python, args.timeout)
    except RunError as err:
        raise UserError(f"Couldn't run the tests ({err}). Is there a syntax error in your fix?")
    first_time = case["status"] == "open"
    if first_time:
        case["attempts"] += 1
    if failing or broken:
        store.save()
        print(bold("\nNOT SOLVED YET"))
        for label, tests in (("Still failing", failing), ("You broke", broken)):
            for test in tests[:10]:
                print(f"  {label}: {test}")
            if len(tests) > 10:
                print(f"  ...and {len(tests) - 10} more")
        return 1
    if first_time:
        case.update(status="solved", score=score(case, minutes), minutes=round(minutes, 1))
        store.save()
        print(bold(f"\nCASE CLOSED in {minutes:.0f} min. {case['score']} points."))
        print(f"Hints: {case['hints']}   Attempts: {case['attempts']}")
    else:
        print(bold("\nYour fix works.") + " This case was already closed, so no new points.")
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            answer = input("Compare with the original fix? [Y/n] ")
        except EOFError:
            answer = "n"
        if answer.strip().lower() in ("", "y", "yes"):
            show_fix(repo, case)
    else:
        print("Run `coldcase reveal` to see the original fix.")
    return 0


def show_fix(repo, case):
    print(bold(f"\nOriginal fix: {case['sha'][:12]}"))
    print(case["message"] + "\n")
    for line in repo.diff(case["parent"], case["sha"], case["source"]).splitlines():
        code = {"+": "32", "-": "31", "@": "36"}.get(line[:1])
        print(paint(code, line) if code else line)


def cmd_reveal(args):
    repo, store, current = context()
    number, case = active_case(store, args.case, current)
    if case["status"] == "open":
        if not args.yes:
            raise UserError(f"This gives up on case #{number} for no points. "
                            "Add --yes if you're sure.")
        case["status"] = "revealed"
        store.save()
    show_fix(repo, case)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="coldcase", description="Solve your codebase's old bugs as detective cases.")
    parser.add_argument("--version", action="version", version=f"coldcase {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help, case=True, runs=False):
        p = sub.add_parser(name, help=help, description=help)
        p.set_defaults(func=func)
        if case:
            p.add_argument("case", nargs="?", type=int, help="case number")
        if runs:
            p.add_argument("--python", help="interpreter with the project's dependencies")
            p.add_argument("--timeout", type=int, default=120, help="seconds per test run")
        return p

    p = add("scan", cmd_scan, "find playable bugs in the git history (runs old code!)",
            case=False, runs=True)
    p.add_argument("--limit", type=int, default=5, help="stop after this many new cases")
    p.add_argument("--max-checks", type=int, default=50, help="most commits to test")
    p.add_argument("-v", "--verbose", action="store_true", help="say why commits are skipped")
    add("list", cmd_list, "show all cases and your score", case=False)
    p = add("open", cmd_open, "start a case (the easiest new one by default)")
    p.add_argument("--dir", help="folder to create the case in (default ~/.coldcase/<project>)")
    p.add_argument("--restart", action="store_true", help="discard your changes and start over")
    add("hint", cmd_hint, "get the next hint, for 20 points")
    add("solve", cmd_solve, "check your fix", runs=True)
    p = add("reveal", cmd_reveal, "show the original fix")
    p.add_argument("--yes", action="store_true", help="give up on an unsolved case")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # █ and ★ on legacy Windows consoles
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        code = args.func(args)
        sys.stdout.flush()
        return code
    except BrokenPipeError:  # e.g. `coldcase reveal | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    except (UserError, GitError, RunError) as err:
        print(f"coldcase: {err}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
