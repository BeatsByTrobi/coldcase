# 🔎 Coldcase

[![Tests](https://github.com/BeatsByTrobi/coldcase/actions/workflows/tests.yml/badge.svg)](https://github.com/BeatsByTrobi/coldcase/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Solve your codebase's old bugs as detective cases.**

Every project has a pile of bugs that somebody already tracked down and fixed.
Coldcase digs them out of your git history, puts the code back to just before the
fix, and hands you the case. You get a failing test, a list of suspects and a clock.

Use it to:

- **Learn a new codebase** by seeing how it really breaks
- **Practise debugging** on real code instead of toy exercises
- **Challenge your team** to beat the person who fixed it first

## A case from start to finish

This one is a real bug from [Click](https://github.com/pallets/click). The output
is shortened.

```text
$ coldcase scan
Searching the archives of click...
  #0001 ★★★ The Mystery of the Option Names Collide After Normalization
  #0002 ★★☆ The Curious Case of the Missing Envvar Sequence
  #0003 ★★★ The Curious Case of the Make Default Short Help

$ coldcase open 2
CASE #0002: "The Curious Case of the Missing Envvar Sequence"
Reported:   Fix `show_envvar` output for a sequence or an empty `envvar`
Evidence:   9 failing test(s)
Suspects:   src/click/core.py
            src/click/formatting.py
            src/click/globals.py
            src/click/utils.py
Difficulty: ★★☆  (par 25 min)

The scene:  ~/.coldcase/click/case-0002
```

Go to that folder, open it in your editor and start digging. Stuck? Ask for a hint.

```text
$ coldcase hint
Hint 1: The culprit is hiding in
  src/click/core.py

$ coldcase solve
CASE CLOSED in 18 min. 80 points.
Compare with the original fix? [Y/n]
```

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
manager on Linux and macOS. You may be asked for permission or your password. If your terminal can't
find it, open a new one. To update, run the same line again.

> [!NOTE]
> Don't use `pip install coldcase`. That name on PyPI belongs to another project.

## Quick start

> [!WARNING]
> Only scan projects you trust. Scanning runs the project's old code and tests on
> your computer, without a security sandbox.

1. Go to a Python project that uses pytest, and activate its virtual environment.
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
| `coldcase scan` | Find playable bugs in the git history |
| `coldcase list` | Show your cases and total score |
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
| `open --dir FOLDER` | Put the case somewhere other than `~/.coldcase` |
| `open 2 --restart` | Throw away your changes to case 2 and start over |
| `reveal --yes` | Give up on an open case and see the answer |

## Scoring

Every case starts at 100 points, and a solved case is always worth at least 10.

| | Cost |
| --- | --- |
| Hint 1: the file | 20 points |
| Hint 2: the function | 20 points |
| Hint 3: the original commit message | 20 points |
| Each minute over par | 1 point, up to 30 |

Par is 10 minutes for ★☆☆, 25 for ★★☆ and 45 for ★★★. Wrong answers are free.
Giving up scores nothing.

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

1. Change `__version__` in `src/coldcase/__init__.py` and push it.
2. Publish a GitHub release with a matching new tag, such as `v0.2.0`.

GitHub then builds the install files and attaches them to the release.

</details>

## License

[MIT](LICENSE)
