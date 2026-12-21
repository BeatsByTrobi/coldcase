# Coldcase

Solve your codebase's old bugs as detective cases.

Coldcase finds bugs your project has already fixed, puts the code back to just
before the fix, and challenges you to crack the case. Use it to learn an
unfamiliar codebase or to keep your debugging sharp.

```text
$ coldcase open
CASE #0001: "The Tax Is Percentage Affair"
Reported:   wrong total from █████
Evidence:   1 failing test(s)
              tests.test_shop::test_tax_is_percentage
Suspects:   shop.py
            till.py
Difficulty: ★☆☆  (par 10 min)
```

## Install

You need git and Python 3.9 or newer.

Linux and macOS:

```bash
curl -fsSL https://github.com/BeatsByTrobi/coldcase/releases/latest/download/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://github.com/BeatsByTrobi/coldcase/releases/latest/download/install.ps1 | iex
```

That gives you a `coldcase` command that works in any folder. Run the same line
again to update. Don't use `pip install coldcase`: that name on PyPI belongs to
another project.

To uninstall on Linux or macOS (use `/usr/local/bin` if you installed as root):

```bash
rm ~/.local/bin/coldcase
```

On Windows:

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\Programs\coldcase"
```

## Play

Run these inside a Python project that uses pytest:

| Command | What it does |
| --- | --- |
| `coldcase scan` | Finds playable bugs in the git history |
| `coldcase list` | Shows your cases and total score |
| `coldcase open [n]` | Starts a case, the easiest new one by default |
| `coldcase hint` | Names the file, then the function, then shows the original commit message |
| `coldcase solve` | Checks your fix |
| `coldcase reveal` | Shows the original fix (`--yes` to give up on an open case) |

`open` creates a separate folder in `~/.coldcase/<project>/`. Fix the bug there
in your own editor, and run `hint` and `solve` from there.

You start with 100 points. Each hint costs 20, and each minute over par costs 1,
up to 30.

**Only scan projects you trust.** Scanning runs the project's old code and tests
on your machine, without a security sandbox.

## How it works

1. `scan` looks for small commits whose message sounds like a bug fix and that
   change both source code and a pytest file.
2. It runs the fix's tests on the code before and after the fix. A commit becomes
   a case only if a test fails before and passes after.
3. The case folder is a new git repo with a single commit, so its history can't
   give the answer away. Names from the fix are blacked out of the description.
4. `solve` tests a copy of your work with the original tests restored. The failing
   tests must pass, and tests that already passed must still pass.

Your checkout is never changed. Cases are stored in `.git/coldcase/`. Nothing is
sent over the network by Coldcase itself.

## Troubleshooting

- **Which Python?** Coldcase uses the active virtualenv, then the project's
  `.venv` or `venv`, then its own Python. Override it with
  `coldcase scan --python path/to/python`. It needs pytest and the project's
  dependencies.
- **No cases found?** `coldcase scan -v` says why each commit was skipped. Old
  commits often need old dependencies. `--max-checks` searches further back.
- **Slow scan?** Each check runs whole test files. Lower `--limit` or `--timeout`.

## Limits

- Python and pytest only.
- The fix and its test must be in the same commit.
- Projects with compiled extensions or generated source files may not work.
- Difficulty is a rough guess from the size of the fix.

## Develop

```bash
pip install -e '.[dev]'
```

```bash
pytest
```

To release, change `__version__` in `src/coldcase/__init__.py`, then
publish a GitHub release with a matching new tag such as `v0.2.0`. GitHub builds
the files and attaches them.

MIT licensed.
