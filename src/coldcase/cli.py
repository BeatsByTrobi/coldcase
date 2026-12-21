"""The coldcase command."""
import argparse
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from . import __version__, ui
from .cases import PAR_MINUTES, Store, candidates, check_solution, plant_tests, score, verify
from .gitrepo import GitError, Repo, init_workspace
from .runner import RunError, check_pytest, find_python

MARKER = "coldcase.json"  # inside the workspace's .git
LEVELS = {1: ("easy", "green"), 2: ("medium", "yellow"), 3: ("hard", "red")}
RANKS = [(2000, "Legend"), (800, "Chief Inspector"), (300, "Inspector"),
         (100, "Detective"), (0, "Rookie")]


class UserError(Exception):
    pass


def pips(case):
    return ui.pips(case["difficulty"], 3, LEVELS[case["difficulty"]][1])


def tag(number):
    return ui.paint(f"#{int(number):04d}", "bold")


def rank(points):
    return next(name for needed, name in RANKS if points >= needed)


def duration(minutes):
    return "under a minute" if minutes < 1 else f"{minutes:.0f} min"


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
    print(ui.paint(f"Searching the archives of {repo.root.name}...", "bold") + "\n")
    with ui.Spinner() as spinner:
        spinner.text = "Reading the git history"
        for cand in candidates(repo):
            if found >= args.limit or checked >= args.max_checks:
                break
            if cand["sha"] in known:
                continue
            checked += 1
            subject = ui.clean(cand["message"].splitlines()[0])
            spinner.text = f"Commit {checked}, {found} found: {subject}"
            try:
                case = verify(repo, cand, python, args.timeout)
            except (RunError, GitError) as err:
                rejected[str(err)] += 1
                if args.verbose:
                    spinner.print(ui.paint(f"  {ui.sym['dot']} skipped {cand['sha'][:9]}: {err}",
                                           "dim"))
                continue
            found += 1
            store.data["python"] = python
            number = store.add(case)
            spinner.print(f"  {tag(number)} {pips(case)} {case['title']}")
    if found:
        print()
    print(f"{ui.paint(found, 'bold')} new case(s) from {checked} suspicious commit(s).")
    for reason, count in rejected.most_common():
        print(ui.paint(f"  {ui.sym['dot']} {count} skipped: {reason}", "dim"))
    if found:
        print()
        ui.tip(f"Run {ui.command('coldcase open')} to start.")
    elif not checked:
        print("No new small fix commits that also changed a pytest file.")
    return 0 if found else 1


def cmd_list(args):
    _, store, _ = context()
    if not store.cases:
        raise UserError("No cases on file. Run `coldcase scan` first.")
    total = solved = 0
    ui_rows = []
    for number, case in store.cases.items():
        status = {"new": ui.paint("new", "cyan"), "open": ui.paint("on the case", "yellow"),
                  "revealed": ui.paint("gave up", "dim")}.get(case["status"])
        if case["status"] == "solved":
            solved += 1
            total += case["score"]
            status = ui.paint(f"{ui.sym['ok']} {case['score']} points", "green")
        room = ui.width() - 4 - 10 - 13
        title = ui.shorten(case["title"], room)
        ui_rows.append(f"{tag(number)} {pips(case)} {title}"
                       + " " * (room - ui.measure(title) + 1) + status)
    ui.box("CASE FILES", ui_rows)
    print(f"\n  Solved  {ui.bar(solved, len(store.cases))} {solved}/{len(store.cases)}")
    print(f"  Score   {ui.paint(total, 'bold', 'yellow')} points")
    print(f"  Rank    {ui.paint(rank(total), 'bold', 'magenta')}")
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
            ui.tip("This case is already open. Use --restart to throw away your changes.\n")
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


def test_name(test):
    return test.split("::", 1)[-1]


def show_case(number, case):
    level, color = LEVELS[case["difficulty"]]
    room = ui.width() - 4 - 12
    tests = [f"{ui.sym['bad']} {test_name(t)}" for t in case["targets"][:5]]
    if len(case["targets"]) > 5:
        tests.append(f"  ...and {len(case['targets']) - 5} more")
    rows = [
        *(ui.paint(line, "bold") for line in ui.wrap(case["title"])), "",
        *ui.field("Reported", ui.wrap(case["brief"], room)), "",
        *ui.field("Evidence", [f"{len(case['targets'])} failing test(s)"]),
        *ui.field("", tests, "red"), "",
        *ui.field("Suspects", case["suspects"], "yellow"), "",
        ui.paint(f"{'Difficulty':<12}", "dim") + f"{pips(case)} {ui.paint(level, color)}, "
        f"par {PAR_MINUTES[case['difficulty']]} min",
    ]
    ui.box(f"CASE #{number:04d}", rows)
    # Outside the box, so long paths stay whole and easy to copy.
    print(f"\nThe scene:  {ui.paint(case['workspace'], 'bold')}")
    print(f"Tests in:   {' '.join(case['test_modules'])}\n")
    ui.tip(f"Fix the bug there, then run {ui.command('coldcase solve')} in that folder.")
    ui.tip(f"Stuck? {ui.command('coldcase hint')} costs 20 points.")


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
        rows = [part for line in lines for part in ui.wrap(line)]
        ui.box(f"HINT {i}: {label}", rows, "yellow")
    left = len(hints) - case["hints"]
    print(f"\nHints used  {ui.pips(case['hints'], len(hints), 'yellow')}")
    if not left:
        ui.tip(f"No hints left. {ui.command('coldcase reveal')} shows the original fix.")
    return 0


def cmd_solve(args):
    repo, store, current = context()
    number, case = active_case(store, args.case, current)
    if not Path(case["workspace"]).exists():
        raise UserError(f"The case folder is gone. Run `coldcase open {number} --restart`.")
    minutes = (time.time() - case["opened_at"]) / 60
    python = find_python(repo.root, args.python or store.data["python"])
    try:
        with ui.Spinner() as spinner:
            spinner.text = "Checking your theory against the evidence"
            failing, broken = check_solution(repo, case, case["workspace"], python, args.timeout)
    except RunError as err:
        raise UserError(f"Couldn't run the tests ({err}). Is there a syntax error in your fix?")
    first_time = case["status"] == "open"
    if first_time:
        case["attempts"] += 1
    if failing or broken:
        store.save()
        total = len(case["targets"])
        fixed = total - len(failing)
        rows = [f"Evidence explained  {ui.bar(fixed, total, color='yellow')} {fixed}/{total}"]
        for label, tests in (("Still failing", failing), ("You broke", broken)):
            if tests:
                rows += ["", ui.paint(f"{label}:", "bold")]
                rows += [ui.paint(ui.shorten(f"  {ui.sym['bad']} {test_name(t)}", ui.width() - 4), "red")
                         for t in tests[:10]]
            if len(tests) > 10:
                rows.append(f"    ...and {len(tests) - 10} more")
        ui.box("NOT SOLVED YET", rows, "red")
        return 1
    if first_time:
        case.update(status="solved", score=score(case, minutes), minutes=round(minutes, 1))
        store.save()
        points = case["score"]
        ui.box("CASE CLOSED", [
            *(ui.paint(line, "bold") for line in ui.wrap(case["title"])), "",
            *ui.field("Time", [f"{duration(minutes)} (par {PAR_MINUTES[case['difficulty']]} min)"]),
            *ui.field("Hints", [str(case["hints"])]),
            *ui.field("Attempts", [str(case["attempts"])]),
            ui.paint(f"{'Score':<12}", "dim") + f"{ui.bar(points, 100)} "
            + ui.paint(f"{points} points", "bold", "yellow"),
        ], "green")
    else:
        ui.ok("Your fix works. This case was already closed, so no new points.")
    print()
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            answer = input("Compare with the original fix? [Y/n] ")
        except EOFError:
            answer = "n"
        if answer.strip().lower() in ("", "y", "yes"):
            show_fix(repo, case)
    else:
        ui.tip(f"Run {ui.command('coldcase reveal')} to see the original fix.")
    return 0


def show_fix(repo, case):
    rows = [part for line in case["message"].splitlines() for part in ui.wrap(line)]
    ui.box(f"ORIGINAL FIX {case['sha'][:12]}", rows, "magenta")
    print()
    for line in repo.diff(case["parent"], case["sha"], case["source"]).splitlines():
        line = ui.clean(line)
        if line.startswith(("diff ", "index ", "--- ", "+++ ")):
            print(ui.paint(line, "bold"))
        else:
            color = {"+": "green", "-": "red", "@": "cyan"}.get(line[:1])
            print(ui.paint(line, color) if color else line)


def cmd_home(args):
    ui.logo()
    print(ui.paint("Solve your codebase's old bugs as detective cases.", "dim")
          + ui.paint(f"  v{__version__}", "dim") + "\n")
    for name, text in (("scan", "find playable bugs in this project"),
                       ("list", "show your cases, score and rank"),
                       ("open", "start a case"), ("hint", "get the next hint"),
                       ("solve", "check your fix"), ("reveal", "show the original fix")):
        print(f"  {ui.command(f'coldcase {name:<8}')} {text}")
    print()
    ui.tip(f"New here? Go to a Python project and run {ui.command('coldcase scan')}.")
    return 0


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
    sub = parser.add_subparsers(dest="command")
    parser.set_defaults(func=cmd_home)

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
    ui.setup()
    args = build_parser().parse_args(argv)
    try:
        code = args.func(args)
        sys.stdout.flush()
        return code
    except BrokenPipeError:  # e.g. `coldcase reveal | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    except (UserError, GitError, RunError) as err:
        ui.error(str(err))
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
