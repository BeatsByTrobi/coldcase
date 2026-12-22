# Coldcase for VS Code

Coldcase turns your project's past bug fixes into detective cases: it puts the old bug
back, and you find the culprit. This extension lets you play without leaving the editor.

![A case open in VS Code](https://raw.githubusercontent.com/BeatsByTrobi/coldcase/main/.github/screenshots/vscode.png)

- See your cases in the side bar, and open one in its own window
- Accuse a suspect, get a hint or check your fix with a click
- See the case you're on in the status bar

## Setup

1. [Install Coldcase](https://github.com/BeatsByTrobi/coldcase#install) 0.6.0 or newer.
2. Download `coldcase-vscode.vsix` from the
   [latest release](https://github.com/BeatsByTrobi/coldcase/releases/latest).
3. In VS Code, open the Extensions view, choose **Install from VSIX** in its menu, and
   pick the file.

Open a git project, click the Coldcase folder in the side bar and choose **Find cases**.
Finding cases runs the project's old code and tests, so only do it in projects you trust.

If VS Code can't find the command, set `coldcase.path` to its full path.
