<div align="center">

<img src="./.github/readme-icon.svg" alt="" width="60" height="60">

<h1>Coldcase</h1>

<p align="center">
  <a href="https://github.com/BeatsByTrobi/coldcase/releases">Changelog</a>
  ·
  <a href="#quick-start">Docs</a>
  ·
  <a href="https://coldcase.lol">Website</a> ·
  <a href="#dashboard">Dashboard</a>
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
  <img src="./.github/screenshots/demo.gif" width="960" alt="A case being solved in the terminal: reading the case file, accusing a suspect, fixing the bug and closing the case">
  <br><sub>This is <code>coldcase demo</code>, a small case you can play right after installing.</sub>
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

To try it first, play the practice case. It needs no project and no setup:

```bash
coldcase demo
```

Then use your own bugs:

1. Go to a project with its dependencies installed. Coldcase works with:
   - **Python**, tested with pytest. Activate the project's virtual environment first.
   - **JavaScript and TypeScript**, tested with Jest or Vitest. Run `npm install` first,
     or whatever the project uses.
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

## VS Code

Play without leaving the editor: open a case, accuse a suspect, get hints and check
your fix from the side bar.

<img src="./.github/screenshots/vscode.png" alt="A case open in VS Code, with its suspects in the side bar" width="100%">

Install Coldcase first. Then download `coldcase-vscode.vsix` from the
[latest release](https://github.com/BeatsByTrobi/coldcase/releases/latest), open the
Extensions view in VS Code, choose **Install from VSIX** in its menu and pick the file.
[More about the extension](vscode/README.md).

## Dashboard

A self-hosted web app for searching and browsing your cases, on your own machine,
with accounts for the people you share it with.

<div align="center">
  <table>
    <tr>
      <td colspan="2">
        <img width="2560" height="1600" alt="The case list, with search and filters on the left and culprits blacked out" src="./.github/screenshots/dashboard.png">
        <br><sub><b>Cases.</b> Search and filter every project. Culprits stay blacked out until you close the case.</sub>
      </td>
    </tr>
    <tr>
      <td width="50%" valign="top">
        <img width="2560" height="1600" alt="A case file in a manila folder, with the report, failing tests, suspects and a blacked-out culprit" src="./.github/screenshots/dashboard-case.png">
        <br><sub><b>Case file.</b> The report, failing tests and suspects. Closed cases show the original fix.</sub>
      </td>
      <td width="50%" valign="top">
        <img width="2560" height="1600" alt="The admin page, with a list of accounts and a form to add one" src="./.github/screenshots/dashboard-accounts.png">
        <br><sub><b>Accounts.</b> Admins add people and choose what each one sees.</sub>
      </td>
    </tr>
    <tr>
      <td width="50%" valign="top">
        <img width="2560" height="1600" alt="The GitHub page, with repositories to add and the commands to scan one" src="./.github/screenshots/dashboard-github.png">
        <br><sub><b>GitHub.</b> Browse your repositories and add them.</sub>
      </td>
      <td width="50%" valign="top">
        <img width="2560" height="1600" alt="The login page, drawn as a closed folder marked Confidential" src="./.github/screenshots/dashboard-login.png">
        <br><sub><b>Login.</b> Everything is behind an account.</sub>
      </td>
    </tr>
  </table>
</div>
<div align="center">
  <sub>Cases are from <a href="https://github.com/pallets/click">Click</a>. The people and repositories are examples.</sub>
</div>

### Install the dashboard

Install it as a background app that starts when you log in:

```sh
coldcase dashboard --install
```

It asks you to choose a password, then runs at <http://127.0.0.1:8420>. Log in as
`admin`. To get its own window and icon, open that page in Chrome or Edge and
choose **Install** from the browser's menu.

It shows every project you scan from now on. To add one you scanned before:

```sh
coldcase dashboard --project path/to/project
```

| Command | What it does |
| --- | --- |
| `coldcase dashboard` | Run it in this terminal until you press Ctrl+C |
| `coldcase dashboard --install` | Run it in the background, starting at login |
| `coldcase dashboard --uninstall` | Remove the background app |
| `coldcase dashboard --set-password` | Change the password of `admin`, for example if you forgot it |
| `coldcase dashboard --set-password NAME` | Change someone else's password |

Linux needs systemd for `--install`. On a server where nobody stays logged in, also
run `loginctl enable-linger`.

### Accounts

Under **Admin** you can add accounts, choose what each one sees, set a new password
or remove someone. Changes apply at once.

- **Admins** see every project and manage accounts and GitHub.
- **Members** see only the projects you tick for them, and can change their own password.

Everyone who can see a project shares its cases, score and badges.

The **Archive** pages show trails, lessons, cold spots and badges.

### Link GitHub

Under **Admin → GitHub**, paste a
[fine-grained token](https://github.com/settings/personal-access-tokens/new) with
read-only access to *Contents*. You can then browse your repositories and add them.

Added repositories are saved in `~/.coldcase/github/`. The dashboard never runs their
code, so finding cases takes one step in a terminal: open that folder, install the
project's dependencies and run `coldcase scan`. The page shows the exact commands.

The token is saved on your machine in `~/.coldcase/github.json`, readable only by your
user, and is sent only to GitHub.

### Docker

```sh
git clone https://github.com/BeatsByTrobi/coldcase
cd coldcase
COLDCASE_PASSWORD='choose a long password' PROJECTS=~/code docker compose up -d
```

`PROJECTS` is the folder that holds your scanned projects. It is mounted read-only,
and the dashboard is published to this computer only, at <http://localhost:8420>. Log
in as `admin` with `COLDCASE_PASSWORD`. Accounts are kept in a Docker volume. The image
has no tools for scanning, so scan on your own machine.

### Security

- Passwords need at least 10 characters. Only salted hashes are saved.
- Five wrong guesses lock that address out for 15 minutes.
- It listens on your own computer only, unless you say otherwise.
- Nothing in the browser can run a project's code or change a case.
- Removing someone or changing their password logs them out at once.
- Answers to unsolved cases are never sent to the browser.
- The pages use no JavaScript and load nothing from other sites. Coldcase itself
  contacts GitHub only if you link it.

To reach it from other computers you need HTTPS. Either give it a certificate:

```sh
coldcase dashboard --host 0.0.0.0 --allow-host myserver.lan --cert cert.pem --key key.pem
```

or keep it on 127.0.0.1 and put a reverse proxy such as Caddy in front, adding
`--behind-proxy --allow-host your.domain`. A VPN is safer still than opening it to
the internet.

## Commands

| Command | What it does |
| --- | --- |
| `coldcase` | Show the home screen |
| `coldcase demo` | Play a small practice case, without any setup |
| `coldcase scan` | Find playable bugs in the git history |
| `coldcase list [--json]` | Show your cases, total score and rank |
| `coldcase open [number]` | Start a case; without a number, the easiest new one |
| `coldcase accuse FILE` | Name the culprit before any hints, for bonus points |
| `coldcase hint` | Get the next hint |
| `coldcase solve` | Check your fix |
| `coldcase reveal` | Show the original fix |
| `coldcase debrief [number]` | Note what caused a bug, in one line |
| `coldcase lessons [word]` | Read your debriefs |
| `coldcase spots` | Show which files keep causing bugs |
| `coldcase trail` | Follow or create a trail of cases |
| `coldcase badges` | Show your badges |
| `coldcase share [number]` | Save an image of a solved case |
| `coldcase dashboard` | Search your cases in a web app |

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
| `demo --restart` | Play the practice case again |
| `reveal --yes` | Give up on an open case and see the answer |

Run `coldcase --version` to see which version you have.

## Scoring

Every case starts at 100 points, and a solved case is always worth at least 10.
Name the culprit with `coldcase accuse` before you use a hint, and it's worth 20 more.
You get one try per case, and a wrong guess costs nothing.

| | Cost |
| --- | --- |
| Hint 1: the file | 20 points |
| Hint 2: the function | 20 points |
| Hint 3: the original commit message | 20 points |
| Each minute over par | 1 point, up to 30 |

Par is 10 minutes for easy cases (●○○), 25 for medium (●●○) and 45 for hard (●●●). Wrong answers are free.
Giving up scores nothing.

Your total earns you a rank: Rookie, Detective (100), Inspector (300), Chief
Inspector (800) and Legend (2000). There are seven badges to earn too, such as solving
a hard case without hints.

`coldcase share` saves an SVG image of a solved case to show off. It has the title and
your result, but no code, file names or project name. Titles come from test names, so
check the title before you share one from private work.

## For teams

### Trails

A trail is a list of cases that teaches someone a codebase. Scan the project, pick the
cases that explain it best, and put them in order:

```sh
coldcase trail create "Welcome" 3 1 5 --about "How orders move through the shop"
```

This saves `.coldcase/trails/welcome.json` in the project. Commit it. You can write a
`note` for each case in that file, and it's shown when someone opens the case.

A new teammate clones the project, installs its dependencies and runs this, again after
each case, until they're done:

```sh
coldcase trail start welcome
```

### Lessons

After you close a case, Coldcase asks what caused the bug. Your answers become a list
you can search with `coldcase lessons` or in the dashboard.

### Cold spots

`coldcase spots` ranks files by how many bug fixes touched them. Fixes behind your
unsolved cases are left out, so it never gives away a culprit. It goes by commit
messages, so treat it as a hint about where to look rather than a verdict.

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

Coldcase doesn't change your project's files, except to add a trail when you create one.
It keeps its records in `.git/coldcase/`, and puts cases in their own folders. There's no AI and no
tracking.

## Troubleshooting

**`pytest is not installed for ...`**
Coldcase is using the wrong Python. Activate the project's virtual environment, or
pass `--python`. It looks for an active environment first, then a `.venv` or `venv`
folder in the project.

**`Jest or Vitest is not installed ...`**
Install the project's dependencies, so that there is a `node_modules` folder next to its
`package.json`. Coldcase uses the Jest or Vitest in there.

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

- It works with pytest, Jest and Vitest. Other test tools aren't supported yet.
- JavaScript monorepos only work if the root `node_modules` has everything the tests need.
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

Two groups of tests need more tools. To run the JavaScript ones, set `COLDCASE_JS` to a
folder with `jest` and `vitest` folders in it, each with that tool installed by npm. To
play a case in a real VS Code, install `@vscode/test-electron` and run
`node vscode/test/run.js`. GitHub runs both for every change.

The public website is in [`website/`](website/), with a small server behind it. It is
separate from the dashboard and lives at <https://coldcase.lol>.

<details>
<summary>Making a release</summary>

Change `__version__` in `src/coldcase/__init__.py` and `version` in
`vscode/package.json`, and push it to `main`. GitHub runs
the tests, builds the files and publishes the release.

</details>

## Credits

Coldcase stands on [git](https://git-scm.com/), [pytest](https://pytest.org/), [Jest](https://jestjs.io/) and
[Vitest](https://vitest.dev/).

## License

Coldcase is free software, released under the [MIT License](LICENSE).
