<div align="center">

<img src="./.github/readme-icon.svg" alt="" width="60" height="60">

<h1>Coldcase</h1>

<p align="center">
  <a href="https://github.com/BeatsByTrobi/coldcase/releases">Changelog</a>
  ·
  <a href="#quick-start">Docs</a>
  ·
  <a href="#troubleshooting">FAQ</a>
</p>

[![Tests](https://img.shields.io/github/actions/workflow/status/BeatsByTrobi/coldcase/tests.yml?style=flat-square&label=tests)](https://github.com/BeatsByTrobi/coldcase/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/BeatsByTrobi/coldcase?style=flat-square&label=release)](https://github.com/BeatsByTrobi/coldcase/releases/latest)
[![License](https://img.shields.io/github/license/BeatsByTrobi/coldcase?style=flat-square&label=license)](./LICENSE)
[![Downloads](https://img.shields.io/github/downloads/BeatsByTrobi/coldcase/total?style=flat-square&label=downloads&color=blue)](https://github.com/BeatsByTrobi/coldcase/releases)

### A detective game made from your own bugs

Coldcase digs old bug fixes out of your git history, puts the code back to how it
was, and asks you to solve the case. All in your **own** terminal and editor.

</div>

<div align="center">
  <table>
    <tr>
      <td colspan="2">
        <img width="1660" height="1030" alt="A case file with the bug report, failing tests, suspect files and difficulty" src="./.github/screenshots/case-file.png">
      </td>
    </tr>
    <tr>
      <td width="50%">
        <img width="1660" height="1030" alt="The Coldcase home screen with its logo and commands" src="./.github/screenshots/home.png">
      </td>
      <td width="50%">
        <img width="1660" height="1030" alt="A closed case worth 80 points, above the list of case files and the player's rank" src="./.github/screenshots/case-closed.png">
      </td>
    </tr>
  </table>
</div>
<div align="center">
  <sub>Real output from scanning <a href="https://github.com/pallets/click">Click</a>.</sub>
</div>

> [!IMPORTANT]
> **Only scan projects you trust.**
>
> Scanning runs the project's old code and tests on your computer, without a
> security sandbox.

## Installation

The installer adds a `coldcase` command that works in any folder. If git or Python
is missing, it installs them too, and may ask for permission or your password.

### Windows

```powershell
irm https://raw.githubusercontent.com/BeatsByTrobi/coldcase/main/install.ps1 | iex
```

Missing programs are installed with `winget`, which comes with Windows 10 and 11.

### Linux

```sh
curl -fsSL https://raw.githubusercontent.com/BeatsByTrobi/coldcase/main/install.sh | sh
```

Missing programs are installed with your distribution's package manager.

### macOS

```sh
curl -fsSL https://raw.githubusercontent.com/BeatsByTrobi/coldcase/main/install.sh | sh
```

Missing programs are installed with [Homebrew](https://brew.sh/) if you have it.
Otherwise Apple's developer tools installer opens; run the line again when it's done.

If your terminal can't find `coldcase`, open a new one. To update, run the same line
again. Don't use `pip install coldcase`: that name on PyPI belongs to another project.

<details>
<summary>Uninstall</summary>

Linux and macOS (if you installed as root, it's in `/usr/local/bin`):

```sh
rm ~/.local/bin/coldcase
```

Windows:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\Programs\coldcase"
```

Your case folders stay in `~/.coldcase` until you delete them.

</details>

## Quick start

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

## Community

Found a bug or have an idea? [Open an issue](https://github.com/BeatsByTrobi/coldcase/issues).

## Contributing

Pull requests are welcome. Coldcase is plain Python with no runtime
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

## Credits

Coldcase stands on [git](https://git-scm.com/) and [pytest](https://pytest.org/).

## License

Coldcase is free software, released under the [MIT License](LICENSE).
