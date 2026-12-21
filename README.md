# 🔎 Coldcase

[![Tests](https://github.com/BeatsByTrobi/coldcase/actions/workflows/tests.yml/badge.svg)](https://github.com/BeatsByTrobi/coldcase/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/BeatsByTrobi/coldcase)](https://github.com/BeatsByTrobi/coldcase/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Solve your codebase's old bugs as detective cases.**

Every project has a pile of bugs that somebody already tracked down and fixed.
Coldcase digs them out of your git history, puts the code back to just before the
fix, and hands you the case. You get a failing test, a list of suspects and a clock.

Use it to:

- **Learn a new codebase** by seeing how it really breaks
- **Practise debugging** on real code instead of toy exercises
- **Challenge your team** to beat the person who fixed it first

[Install](#install) • [Quick start](#quick-start) • [Commands](#commands) •
[Scoring](#scoring) • [Troubleshooting](#troubleshooting) • [Contributing](#contributing)

## Features

- **Real bugs** from your own project's history, each one checked to be solvable
- **Case files** with a bug report, failing tests, suspects and a difficulty rating
- **Three hints**, from the file down to the original commit message
- **Automatic judging** that you can't cheat by editing the tests
- **Scores and ranks**, from Rookie to Legend
- **Colourful terminal output** that turns plain when piped

## A case from start to finish

This is a real bug from [Click](https://github.com/pallets/click).

**1. Scan a project for old bugs**

<img src="docs/scan.png" width="690" alt="The coldcase home screen, and a scan that finds four cases in Click">

**2. Open a case** and start digging in your own editor

<img src="docs/open.png" width="830" alt="A case file with the bug report, the failing tests, four suspect files and the difficulty">

**3. Get hints if you're stuck, then close the case**

<img src="docs/solve.png" width="830" alt="A hint, a failed attempt, and then a closed case worth 80 points">

## Install

**Linux and macOS**

```bash
curl -fsSL https://raw.githubusercontent.com/BeatsByTrobi/coldcase/main/install.sh | sh
```

**Windows (PowerShell)**

```powershell
irm https://raw.githubusercontent.com/BeatsByTrobi/coldcase/main/install.ps1 | iex
```

This adds a `coldcase` command that works in any folder. It also installs git and
Python if you don't have them, using `winget` on Windows and your system's package
manager on Linux and macOS. You may be asked for permission or your password.

If your terminal can't find `coldcase`, open a new one. To update, run the same line
again.

> [!NOTE]
> Don't use `pip install coldcase`. That name on PyPI belongs to another project.

**Works on** Linux, macOS and Windows with Python 3.9 or newer.

## Quick start

> [!WARNING]
> Only scan projects you trust. Scanning runs the project's old code and tests on
> your computer, without a security sandbox.

1. Go to a Python project that uses pytest, and activate its virtual environment.
   The project's dependencies and pytest need to be installed there.
2. Find some cases:

   ```bash
   coldcase scan
   ```

3. Open the easiest one:

   ```bash
   coldcase open
   ```

4. Fix the bug in the folder it prints, then run this in that folder:

   ```bash
   coldcase solve
   ```

## Commands

| Command | What it does |
| --- | --- |
| `coldcase` | Show the home screen |
| `coldcase scan` | Find playable bugs in the git history |
| `coldcase list` | Show your cases, total score and rank |
| `coldcase open [number]` | Start a case; without a number, the easiest new one |
| `coldcase hint` | Get the next hint |
| `coldcase solve` | Check your fix |
| `coldcase reveal` | Show the original fix |

Useful options:

| Option | What it does |
| --- | --- |
| `scan --limit 10` | Look for up to 10 new cases (default 5) |
| `scan --max-checks 200` | Search further back in the history (default 50 commits) |
| `scan --python PATH` | Use a specific Python to run the project's tests |
| `scan -v` | Say why each commit was skipped |
| `scan --timeout 300` | Allow more seconds for each test run (default 120); `solve` takes it too |
| `open --dir FOLDER` | Put the case somewhere other than `~/.coldcase` |
| `open 2 --restart` | Throw away your changes to case 2 and start over |
| `reveal --yes` | Give up on an open case and see the answer |

Run `coldcase --version` to see which version you have.

## Scoring

Every case starts at 100 points, and a solved case is always worth at least 10.

| | Cost |
| --- | --- |
| Hint 1: the file | 20 points |
| Hint 2: the function | 20 points |
| Hint 3: the original commit message | 20 points |
| Each minute over par | 1 point, up to 30 |

Par is 10 minutes for easy cases (●○○), 25 for medium (●●○) and 45 for hard (●●●). Wrong answers are free.
Giving up scores nothing.

Your total earns you a rank: Rookie, Detective (100), Inspector (300), Chief
Inspector (800) and Legend (2000).

## How it works

1. **Find.** Coldcase looks for small commits that sound like a bug fix and change
   both the code and a test.
2. **Prove.** It runs the new tests on the code before and after the fix. A commit
   only becomes a case if a test fails before and passes after, so every case has
   a known solution.
3. **Hide.** Your case folder is a fresh git repo with no history to peek at. Names
   that point to the culprit are blacked out of the report, though test names can
   still be a clue.
4. **Judge.** `solve` checks a copy of your work against the original tests, so
   editing the tests won't help. You also can't break tests that passed before.

Coldcase doesn't change your project's files. It keeps its records in
`.git/coldcase/`, and puts cases in their own folders. There's no account, no AI and
no tracking.

## Troubleshooting

**`pytest is not installed for ...`**
Coldcase is using the wrong Python. Activate the project's virtual environment, or
pass `--python`. It looks for an active environment first, then a `.venv` or `venv`
folder in the project.

**No cases found**
Run `coldcase scan -v` to see why commits were skipped. Common reasons are fixes
without a test, and old commits that need older dependencies. `--max-checks`
searches further back.

**Scanning is slow**
Each check runs whole test files, sometimes twice. Try `--limit 1`.

**I don't want colours**
Set the `NO_COLOR` environment variable to any value. Colours are already off when
you pipe the output somewhere.

## Limits

- It only works with Python projects that use pytest.
- The fix and its test must be in the same commit.
- Projects with compiled extensions or generated code may not work.
- Difficulty is a rough guess based on the size of the fix.

## Uninstall

Linux and macOS (if you installed as root, it's in `/usr/local/bin`):

```bash
rm ~/.local/bin/coldcase
```

Windows:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\Programs\coldcase"
```

Your case folders stay in `~/.coldcase` until you delete them.

## Contributing

Bug reports and pull requests are welcome. Coldcase is plain Python with no runtime
dependencies. To work on it:

```bash
git clone https://github.com/BeatsByTrobi/coldcase
cd coldcase
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest
```

On Windows, activate with `.venv\Scripts\activate` instead.

<details>
<summary>Making a release</summary>

Change `__version__` in `src/coldcase/__init__.py` and push it to `main`. GitHub runs
the tests, builds the files and publishes the release.

</details>

## License

[MIT](LICENSE)
