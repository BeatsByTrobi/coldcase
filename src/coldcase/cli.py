"""The coldcase command."""
import argparse
import json
import os
import shutil
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from . import __version__, auth, dashboard, demo, progress, projects, service, trails, ui
from .cases import (ACCUSE_BONUS, PAR_MINUTES, Store, accuse, candidate, candidates,
                    check_solution, plant_tests, score, verify)
from .gitrepo import GitError, Repo, init_workspace
from .runner import RunError, find_runner, find_runners, link_modules

MARKER = "coldcase.json"  # inside the workspace's .git
LEVELS = {1: ("easy", "green"), 2: ("medium", "yellow"), 3: ("hard", "red")}

class UserError(Exception):
    pass


def pips(case):
    return ui.pips(case["difficulty"], 3, LEVELS[case["difficulty"]][1])


def tag(number):
    return ui.paint(f"#{int(number):04d}", "bold")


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


def project():
    """Like context(), for commands that are about the whole project."""
    repo, store, _ = context()
    return repo, store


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


def add_case(store, case, runner):
    if runner.kind == "python":
        store.data["python"] = runner.python
    return store.add(case)


def cmd_scan(args):
    repo, store, current = context()
    if current:
        raise UserError("You're inside a case. Run scan from the original project.")
    runners = find_runners(repo.root, args.python, store.data["python"])
    projects.remember(repo.root)
    known = {c["sha"] for c in store.cases.values()}
    found, checked, rejected = 0, 0, Counter()
    print(ui.paint(f"Searching the archives of {repo.root.name}...", "bold") + "\n")
    with ui.Spinner() as spinner:
        spinner.text = "Reading the git history"
        for cand in candidates(repo, tuple(runners)):
            if found >= args.limit or checked >= args.max_checks:
                break
            if cand["sha"] in known:
                continue
            checked += 1
            subject = ui.clean(cand["message"].splitlines()[0])
            spinner.text = f"Commit {checked}, {found} found: {subject}"
            try:
                case = verify(repo, cand, runners[cand["kind"]], args.timeout)
            except (RunError, GitError) as err:
                rejected[str(err)] += 1
                if args.verbose:
                    spinner.print(ui.paint(f"  {ui.sym['dot']} skipped {cand['sha'][:9]}: {err}",
                                           "dim"))
                continue
            found += 1
            number = add_case(store, case, runners[case["kind"]])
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
        print("No new small fix commits that also changed a test.")
    return 0 if found else 1


def cmd_list(args):
    repo, store, current = context()
    if args.json:
        # For editors and scripts. Only what a player may know: never the culprit.
        keys = ("title", "status", "difficulty", "brief", "suspects", "targets", "hints",
                "accused", "accusation", "score", "workspace", "debrief", "note")
        print(json.dumps({"project": str(repo.root), "current": current, "cases": [
            {"number": int(n), "par": PAR_MINUTES[c["difficulty"]],
             **{k: c[k] for k in keys if c.get(k) is not None}}
            for n, c in store.cases.items()]}))
        return 0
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
    print(f"  Rank    {ui.paint(progress.rank(total), 'bold', 'magenta')}")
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
    return open_case(repo, store, number, args.dir, args.restart)


def open_case(repo, store, number, folder=None, restart=False):
    case = get_case(store, number)
    root = Path(folder) if folder else Path.home() / ".coldcase" / repo.root.name
    space = Path(case.get("workspace") or root.expanduser().absolute() / f"case-{number:04d}")
    if space.exists():
        ours = (space / ".git" / MARKER).exists()
        if restart and ours:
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
    if case.get("kind") == "js":  # after the first commit, so git never looks inside
        with open(space / ".git" / "info" / "exclude", "a", encoding="utf-8") as exclude:
            exclude.write("node_modules\n")
        link_modules(repo.root, space)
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
        *([*ui.field("Note", ui.wrap(case["note"], room), "cyan"), ""] if case.get("note") else []),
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
    if not case["hints"] and not case.get("accused"):
        ui.tip(f"Know who did it? {ui.command('coldcase accuse FILE')} is worth "
               f"{ACCUSE_BONUS} points, but you only get one try.")
    ui.tip(f"Stuck? {ui.command('coldcase hint')} costs 20 points.")


def cmd_accuse(args):
    _, store, current = context()
    number, case = active_case(store, args.case, current)
    if case["status"] != "open":
        raise UserError(f"Case #{number} is already closed.")
    if case.get("accused"):
        raise UserError(f"You already accused {case['accused']}. You only get one try per case.")
    if case["hints"]:
        raise UserError("You've had a hint on this case, so it's too late to accuse anyone.")
    if not args.suspect:
        ui.box("SUSPECTS", [f"{i}  {p}" for i, p in enumerate(case["suspects"], 1)], "yellow")
        ui.tip(f"Accuse one with {ui.command('coldcase accuse FILE')}, or its number. "
               "You only get one try.")
        return 0
    try:
        accused = accuse(case, args.suspect)
    except ValueError as err:
        raise UserError(str(err))
    store.save()
    if case["accusation"] == "right":
        ui.ok(f"{accused} did it. That's {ACCUSE_BONUS} bonus points once you fix the bug.")
        return 0
    print(f"{ui.paint(ui.sym['bad'], 'bold', 'red')} {accused} has an alibi. "
          "No bonus, but no harm done.")
    return 1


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
    runner = find_runner(case.get("kind", "python"), repo.root, args.python, store.data["python"])
    try:
        with ui.Spinner() as spinner:
            spinner.text = "Checking your theory against the evidence"
            failing, broken = check_solution(repo, case, case["workspace"], runner, args.timeout)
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
        before = progress.earned(store.cases.values())
        case.update(status="solved", score=score(case, minutes), minutes=round(minutes, 1))
        store.save()
        points = case["score"]
        ui.box("CASE CLOSED", [
            *(ui.paint(line, "bold") for line in ui.wrap(case["title"])), "",
            *ui.field("Time", [f"{duration(minutes)} (par {PAR_MINUTES[case['difficulty']]} min)"]),
            *ui.field("Hints", [str(case["hints"])]),
            *ui.field("Attempts", [str(case["attempts"])]),
            *(ui.field("Accusation", [f"Right, {ACCUSE_BONUS} bonus points"])
              if case.get("accusation") == "right" else []),
            ui.paint(f"{'Score':<12}", "dim") + f"{ui.bar(min(points, 100), 100)} "
            + ui.paint(f"{points} points", "bold", "yellow"),
        ], "green")
        for name in progress.earned(store.cases.values()):
            if name not in before:
                ui.ok(f"New badge: {ui.paint(name, 'bold', 'yellow')}")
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
        if not case.get("debrief"):
            print()
            ask_debrief(store, case)
    else:
        ui.tip(f"Run {ui.command('coldcase reveal')} to see the original fix.")
        ui.tip(f"Note what caused it with {ui.command('coldcase debrief')}.")
    if case.get("kind") == "demo":
        ui.tip(f"Now try your own bugs: go to a project and run {ui.command('coldcase scan')}.")
    return 0


def cmd_demo(args):
    folder = demo.home()
    repo = demo.project(folder)
    store = Store(repo)
    case = store.cases.get("1")
    if case and args.restart:
        space = Path(case.get("workspace") or folder / "case-0001")
        if (space / ".git" / MARKER).exists():
            remove_tree(space)
        store.data["cases"] = {}
        case = None
    if case and case["status"] in progress.CLOSED:
        ui.ok("You've already closed the demo case.")
        ui.tip(f"Play it again with {ui.command('coldcase demo --restart')}, or go to one of "
               f"your projects and run {ui.command('coldcase scan')}.")
        return 0
    if not case:
        store.add(demo.make_case(repo))
        print("A practice case, in a small made-up project. Someone has been overcharging "
              "the regulars.\n")
    return open_case(repo, store, 1, folder)


def save_debrief(store, case, text):
    text = " ".join(ui.clean(text).split())[:300]
    if not text:
        return False
    case["debrief"] = text
    store.save()
    return True


def ask_debrief(store, case):
    try:
        text = input("What caused this bug, in one line? (Enter to skip) ")
    except EOFError:
        return
    if save_debrief(store, case, text):
        ui.ok("Added to your lessons.")


def closed_case(store, number, current, *statuses):
    number = number or current
    if number is None:
        raise UserError("Which case? Give its number, or run this inside the case folder.")
    case = get_case(store, number)
    if case["status"] not in statuses:
        raise UserError(f"Case #{number} isn't {'solved' if len(statuses) == 1 else 'closed'} yet.")
    return int(number), case


def cmd_debrief(args):
    _, store, current = context()
    number, case = closed_case(store, args.case, current, "solved", "revealed")
    if args.message is not None:
        text = sys.stdin.read() if args.message == "-" else args.message
        if not save_debrief(store, case, text):
            raise UserError("The debrief is empty.")
        ui.ok(f"Saved the debrief for case #{number}.")
        return 0
    if case.get("debrief"):
        print(case["debrief"])
        ui.tip(f"Change it with {ui.command(f'coldcase debrief {number} -m TEXT')}.")
    elif sys.stdin.isatty():
        ask_debrief(store, case)
    else:
        raise UserError("Add the text with -m.")
    return 0


def cmd_lessons(args):
    _, store = project()
    rows = [(n, c) for n, c in store.cases.items()
            if c.get("debrief") and (args.search or "").casefold() in c["debrief"].casefold()]
    if not rows:
        raise UserError("No lessons found." if args.search else
                        "No lessons yet. Close a case, then run `coldcase debrief`.")
    lines = []
    for number, case in rows:
        lines += [*([""] if lines else []), f"{tag(number)} {ui.shorten(case['title'], ui.width() - 10)}",
                  *(ui.paint(line, "yellow") for line in ui.wrap(case["debrief"]))]
    ui.box("LESSONS", lines)
    return 0


def cmd_badges(args):
    _, store = project()
    rows = []
    for name, how, have, needed in progress.badges(store.cases.values()):
        done = have >= needed
        mark = ui.paint(ui.sym["on"], "yellow") if done else ui.paint(ui.sym["off"], "dim")
        left = "" if done or needed == 1 else f" ({have}/{needed})"
        rows.append(f"{mark} " + ui.paint(f"{name:<16}", *(["bold"] if done else ["dim"]))
                    + ui.shorten(how + left, ui.width() - 4 - 18))
    ui.box("BADGES", rows, "yellow")
    return 0


def cmd_spots(args):
    repo, store = project()
    spots, hidden = progress.cold_spots(repo, store.cases.values(), args.limit)
    if not spots:
        raise UserError("No bug fixes found in this project's history.")
    most, room = spots[0][1], ui.width() - 4 - 12 - 12 - 15
    rows = [ui.paint(f"{'File':<{room}} {'Fixes':<16} {'Changes':<8} Last fix", "dim")]
    for path, fixes, changes, last in spots:
        path = ui.shorten(ui.clean(path), room)
        rows.append(path + " " * (room - ui.measure(path) + 1)
                    + ui.bar(fixes, most, 10, "red") + f" {fixes:<5} {changes:<8} "
                    + ui.shorten(progress.ago(last), 12))
    ui.box("COLD SPOTS", rows, "red")
    print("\nThe files that bug fixes keep coming back to.")
    if hidden:
        ui.tip(f"{hidden} unsolved case(s) left out, so this gives nothing away.")
    return 0


def cmd_share(args):
    _, store, current = context()
    number, case = closed_case(store, args.case, current, "solved")
    path = Path(args.output or f"case-{number:04d}.svg").expanduser()
    if path.exists() and not args.output:
        raise UserError(f"{path} already exists. Choose a name with --output.")
    path.write_text(progress.share_card(case), encoding="utf-8")
    ui.ok(f"Saved {ui.paint(path.absolute(), 'bold')}")
    ui.tip("It shows the title and your result, but no code or project name.")
    return 0


def cmd_trail(args):
    repo, store = project()
    if args.action == "create":
        if not args.name or not args.cases:
            raise UserError('Give a name and case numbers: coldcase trail create "Welcome" 3 1 5')
        chosen = [get_case(store, n) for n in dict.fromkeys(args.cases)]
        path = trails.create(repo, args.name, chosen, args.about or "")
        ui.ok(f"Saved {ui.paint(path, 'bold')}")
        ui.tip("Commit that file. You can add a note for each case in it first.")
        ui.tip(f"Teammates run {ui.command(f'coldcase trail start {trails.slug(args.name)}')}.")
        return 0
    if args.action == "start":
        if not args.name:
            raise UserError("Which trail? Run `coldcase trail` to see them.")
        return start_trail(repo, store, trails.find(repo, args.name), args)
    found = trails.load(repo)
    if not found:
        raise UserError('No trails yet. Make one with: coldcase trail create "Welcome" 3 1 5')
    for trail in found:
        steps = trails.progress(trail, store.cases)
        closed = sum(bool(c and c["status"] in progress.CLOSED) for *_, c in steps)
        rows = [*ui.wrap(trail["about"]), ""] if trail["about"] else []
        rows.append(f"{ui.bar(closed, len(steps))} {closed}/{len(steps)}")
        ui.box(ui.clean(trail["name"]), rows)
        ui.tip(f"Continue with {ui.command('coldcase trail start ' + trail['id'])}")
    return 0


def start_trail(repo, store, trail, args):
    """Open the trail's next case, adding it first if this copy doesn't have it."""
    skipped = 0
    for position, step in enumerate(trail["steps"], 1):
        number, case = next(((int(n), c) for n, c in store.cases.items()
                             if c["sha"] == step["sha"]), (None, None))
        if case and case["status"] in progress.CLOSED:
            continue
        if not case:
            runners = find_runners(repo.root, args.python, store.data["python"])
            projects.remember(repo.root)
            try:
                with ui.Spinner() as spinner:
                    spinner.text = f"Preparing case {position} of {len(trail['steps'])}"
                    found = repo.commit(step["sha"])
                    cand = found and candidate(repo, *found, tuple(runners))
                    if not cand:
                        raise RunError("that commit can't be a case")
                    case = verify(repo, cand, runners[cand["kind"]], args.timeout)
            except GitError:
                ui.tip(f"Skipped case {position}: its commit isn't in your copy. Try `git fetch`.")
                skipped += 1
                continue
            except RunError as err:
                ui.tip(f"Skipped case {position}: {err}.")
                skipped += 1
                continue
            number = add_case(store, case, runners[case["kind"]])
        if step["note"]:
            case["note"] = ui.clean(step["note"])[:1000]
            store.save()
        print(ui.paint(f"{ui.clean(trail['name'])}, case {position} of {len(trail['steps'])}",
                       "bold") + "\n")
        return cmd_open(argparse.Namespace(case=number, dir=None, restart=False))
    if skipped:
        raise UserError(f"{skipped} case(s) on this trail don't work here.")
    ui.ok(f"You've finished {ui.clean(trail['name'])}.")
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


def projects_in(folders):
    """Scanned projects directly inside these folders."""
    return [str(p) for folder in folders for p in sorted(Path(folder).glob("*"))
            if (p / ".git" / "coldcase" / "cases.json").is_file()]


def manage_app(args):
    """The --install family of options. Returns None if none was used."""
    if args.uninstall:
        removed = service.uninstall()
        ui.ok("Removed the background app." if removed else "The background app isn't installed.")
        return 0
    if args.restart_if_installed:
        if service.installed():
            service.stop()
            service.start()
            ui.ok("Restarted the dashboard.")
        return 0
    if args.status:
        print("installed" if service.installed() else "not installed")
        return 0
    if not args.install:
        return None
    if args.host != "127.0.0.1" or args.cert or args.key or args.behind_proxy or args.allow_http:
        raise UserError("--install serves this computer only. Use Docker or run "
                        "`coldcase dashboard` yourself to reach it from elsewhere.")
    # The background copy can't ask for a password, so settle it now.
    auth.open_accounts()
    service.install(args.port)
    ui.ok(f"Installed. Your dashboard is at {ui.command(f'http://127.0.0.1:{args.port}')}")
    ui.tip("It starts by itself when you log in.")
    ui.tip(f"Remove it with {ui.command('coldcase dashboard --uninstall')}.")
    return 0


def watch_for_stop(server):
    """Windows has no service manager to stop us, so watch for a file."""
    service.stop_file().unlink(missing_ok=True)  # left over from last time

    def wait():
        while not service.stop_file().exists():
            time.sleep(0.5)
        server.shutdown()
    threading.Thread(target=wait, daemon=True).start()


def cmd_dashboard(args):
    if args.set_password:
        auth.ask_password(auth.Accounts(), args.set_password)
        ui.ok(f"Password saved for {args.set_password}.")
        return 0
    extra = [str(Repo(Path(path)).root) for path in args.project or []]
    try:
        extra.append(str(context()[0].root))  # the project you're standing in
    except (GitError, UserError, OSError):
        pass
    for root in extra:
        projects.remember(root)
    done = manage_app(args)
    if done is not None:
        return done

    def known():  # re-read, so new scans appear without a restart
        return list(dict.fromkeys(projects.load() + extra + projects_in(args.projects_in or [])))

    try:
        server = dashboard.create(
            auth.Guard(auth.open_accounts()), known, args.host, args.port, args.cert, args.key,
            args.allow_host or [], args.behind_proxy, args.allow_http)
    except (ValueError, auth.AuthError) as err:
        raise UserError(str(err))
    except OSError as err:
        raise UserError(f"can't listen on {args.host} port {args.port}: {err}. Try --port.")
    scheme = "https" if args.cert else "http"
    host = f"[{args.host}]" if ":" in args.host else args.host
    if args.host in ("0.0.0.0", "::"):
        host = args.allow_host[0]
    ui.ok(f"Dashboard running at {ui.command(f'{scheme}://{host}:{server.server_port}')}")
    if len(server.guard.accounts.users) == 1:
        ui.tip(f"Log in as {next(iter(server.guard.accounts.users))}.")
    ui.tip("Press Ctrl+C to stop.")
    sys.stdout.flush()
    if args.service and sys.platform == "win32":
        watch_for_stop(server)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


def cmd_home(args):
    ui.logo()
    print(ui.paint("Solve your codebase's old bugs as detective cases.", "dim")
          + ui.paint(f"  v{__version__}", "dim") + "\n")
    for name, text in (("demo", "try a small case, without any setup"),
                       ("scan", "find playable bugs in this project"),
                       ("list", "show your cases, score and rank"),
                       ("open", "start a case"), ("accuse", "name the culprit for bonus points"),
                       ("hint", "get the next hint"),
                       ("solve", "check your fix"), ("reveal", "show the original fix"),
                       ("lessons", "read what past bugs taught you"),
                       ("spots", "see which files keep causing bugs"),
                       ("trail", "follow cases a teammate picked"),
                       ("badges", "see what you've earned"),
                       ("dashboard", "search your cases in a web app")):
        print(f"  {ui.command(f'coldcase {name:<9}')} {text}")
    print()
    ui.tip(f"New here? Run {ui.command('coldcase demo')} to try a small case first.")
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

    p = add("demo", cmd_demo, "try a small case first, without any setup", case=False)
    p.add_argument("--restart", action="store_true", help="play it again from the start")
    p = add("scan", cmd_scan, "find playable bugs in the git history (runs old code!)",
            case=False, runs=True)
    p.add_argument("--limit", type=int, default=5, help="stop after this many new cases")
    p.add_argument("--max-checks", type=int, default=50, help="most commits to test")
    p.add_argument("-v", "--verbose", action="store_true", help="say why commits are skipped")
    p = add("list", cmd_list, "show all cases and your score", case=False)
    p.add_argument("--json", action="store_true", help="print the cases as JSON, for other tools")
    p = add("open", cmd_open, "start a case (the easiest new one by default)")
    p.add_argument("--dir", help="folder to create the case in (default ~/.coldcase/<project>)")
    p.add_argument("--restart", action="store_true", help="discard your changes and start over")
    add("hint", cmd_hint, "get the next hint, for 20 points")
    p = add("accuse", cmd_accuse, "name the culprit before any hints, for bonus points",
            case=False)
    p.add_argument("suspect", nargs="?", help="a suspect's file name or number")
    p.add_argument("--case", type=int, help="case number")
    add("solve", cmd_solve, "check your fix", runs=True)
    p = add("debrief", cmd_debrief, "note what caused a bug, in one line")
    p.add_argument("-m", "--message", metavar="TEXT", help="the note, or - to read it from input")
    p = add("lessons", cmd_lessons, "read your debriefs", case=False)
    p.add_argument("search", nargs="?", help="only show lessons containing this")
    p = add("spots", cmd_spots, "show which files keep causing bugs", case=False)
    p.add_argument("--limit", type=int, default=15, help="most files to show (default 15)")
    p = add("trail", cmd_trail, "follow or create a trail of cases for learning a codebase",
            case=False, runs=True)
    p.add_argument("action", nargs="?", choices=["create", "start"],
                   help="start (or continue) a trail, or create one")
    p.add_argument("name", nargs="?", help="the trail's name")
    p.add_argument("cases", nargs="*", type=int, help="case numbers, in order, for create")
    p.add_argument("--about", help="a sentence to introduce the trail")
    add("badges", cmd_badges, "show your badges", case=False)
    p = add("share", cmd_share, "save an image of a solved case, with no code on it")
    p.add_argument("--output", "-o", metavar="FILE", help="where to save it (an SVG image)")
    p = add("reveal", cmd_reveal, "show the original fix")
    p.add_argument("--yes", action="store_true", help="give up on an unsolved case")
    p = add("dashboard", cmd_dashboard, "search your cases in a password-protected web app",
            case=False)
    p.add_argument("--install", action="store_true",
                   help="run in the background and start when you log in")
    p.add_argument("--uninstall", action="store_true", help="remove the background app")
    p.add_argument("--status", action="store_true", help="say whether it is installed")
    p.add_argument("--set-password", nargs="?", const=auth.FIRST_ADMIN, metavar="USERNAME",
                   help="change an account's password and exit (default: admin)")
    p.add_argument("--port", type=int, default=8420, help="port to listen on (default 8420)")
    p.add_argument("--host", default="127.0.0.1",
                   help="address to listen on (default 127.0.0.1, this computer only)")
    p.add_argument("--project", action="append", metavar="FOLDER", help="also show this project")
    p.add_argument("--projects-in", action="append", metavar="FOLDER",
                   help="show every scanned project inside this folder")
    p.add_argument("--cert", help="TLS certificate file, to serve HTTPS")
    p.add_argument("--key", help="TLS private key file")
    p.add_argument("--allow-host", action="append", metavar="NAME",
                   help="a host name you will browse to")
    p.add_argument("--behind-proxy", action="store_true",
                   help="a reverse proxy in front handles HTTPS")
    p.add_argument("--allow-http", action="store_true",
                   help="plain HTTP beyond this computer (only if something else protects it)")
    p.add_argument("--service", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--restart-if-installed", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv=None):
    # A windowless Python on Windows has no output streams at all.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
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
    except (UserError, GitError, RunError, auth.AuthError, service.ServiceError,
            trails.TrailError) as err:
        ui.error(str(err))
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
