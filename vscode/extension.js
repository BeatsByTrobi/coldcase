// Coldcase in VS Code: a thin layer over the `coldcase` command.
// Every rule and score lives there. This only passes it fixed words and case numbers.
const vscode = require('vscode');
const { execFile } = require('child_process');
const path = require('path');

const LEVELS = { 1: 'Easy', 2: 'Medium', 3: 'Hard' };
const STATUS = {
  new: ['New', 'folder'], open: ['On the case', 'folder-opened'],
  solved: ['Solved', 'pass'], revealed: ['Gave up', 'circle-slash'],
};

let state = { cases: [], current: null };
let status;
const changed = new vscode.EventEmitter();

const command = () => vscode.workspace.getConfiguration('coldcase').get('path') || 'coldcase';
const folder = () => vscode.workspace.workspaceFolders?.find((f) => f.uri.scheme === 'file')?.uri.fsPath;

// Stops Windows from running a coldcase.cmd that a project has in its own folder.
const SAFE = { NoDefaultCurrentDirectoryInExePath: '1' };

/** Run coldcase quietly. Resolves to { code, out, err }; code is 'ENOENT' when it isn't installed. */
function run(args) {
  const windows = process.platform === 'win32'; // where the command is a .cmd file
  return new Promise((resolve) => {
    execFile(windows ? `"${command()}"` : command(), args, {
      cwd: folder(), shell: windows, windowsHide: true, maxBuffer: 1 << 26,
      env: { ...process.env, ...SAFE, PYTHONIOENCODING: 'utf-8' },
    }, (error, out, err) => resolve({ code: error ? error.code : 0, out, err }));
  });
}

/** Run coldcase in the terminal, where its boxes, colours and questions work. */
async function show(name, args) {
  const task = new vscode.Task({ type: 'coldcase' }, vscode.TaskScope.Workspace, name, 'Coldcase',
    new vscode.ShellExecution(command(), args, { cwd: folder(), env: SAFE }));
  task.presentationOptions = { clear: true, focus: true, showReuseMessage: false };
  const done = new Promise((resolve) => {
    const listener = vscode.tasks.onDidEndTaskProcess((event) => {
      if (event.execution.task.name === name) {
        listener.dispose();
        resolve(event.exitCode);
      }
    });
  });
  await vscode.tasks.executeTask(task);
  const code = await done;
  await refresh();
  return code;
}

async function refresh() {
  let mode = 'none';
  state = { cases: [], current: null };
  if (folder()) {
    const { code, out, err } = await run(['list', '--json']);
    if (code === 0) {
      try {
        state = JSON.parse(out);
        mode = state.cases.length ? 'ready' : 'empty';
      } catch {
        mode = 'missing';
      }
    } else if (!/not a git repository/i.test(err)) {
      mode = 'missing';
    }
  }
  const active = current();
  vscode.commands.executeCommand('setContext', 'coldcase.state', mode);
  vscode.commands.executeCommand('setContext', 'coldcase.onCase', active?.status === 'open');
  if (active) {
    status.text = `$(folder-opened) Case ${active.number}: ${STATUS[active.status][0]}`;
    status.tooltip = active.title;
    status.show();
  } else {
    status.hide();
  }
  changed.fire();
}

const current = () => state.cases.find((c) => c.number === state.current);

function leaf(label, description, icon) {
  const item = new vscode.TreeItem(label);
  item.description = description;
  if (icon) item.iconPath = new vscode.ThemeIcon(icon);
  return item;
}

const tree = {
  onDidChangeTreeData: changed.event,
  getTreeItem: (item) => item,
  getChildren(parent) {
    if (parent) return parent.details;
    // Inside a case, show only that case. In the project, show them all.
    return (current() ? [current()] : state.cases).map(caseItem);
  },
};

function caseItem(c) {
  const [label, icon] = STATUS[c.status] || STATUS.new;
  const here = c.number === state.current;
  const item = new vscode.TreeItem(c.title, here
    ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.Collapsed);
  item.id = `case-${c.number}`;
  item.description = c.status === 'solved' ? `${c.score} points` : label;
  item.iconPath = new vscode.ThemeIcon(icon);
  item.contextValue = here ? 'here' : 'case';
  item.number = c.number;
  item.tooltip = c.brief;
  item.details = [
    leaf(c.brief, '', 'note'),
    ...(c.note ? [leaf(c.note, '', 'comment')] : []),
    leaf(LEVELS[c.difficulty], `par ${c.par} min, ${c.hints} hints used`, 'dashboard'),
    ...c.suspects.map((file) => {
      const suspect = leaf(file, file === c.accused
        ? (c.accusation === 'right' ? 'did it' : 'has an alibi') : 'suspect', 'file-code');
      if (here && folder()) {
        suspect.command = {
          command: 'vscode.open', title: 'Open',
          arguments: [vscode.Uri.file(path.join(folder(), file))],
        };
      }
      return suspect;
    }),
    ...(c.debrief ? [leaf(c.debrief, 'debrief', 'book')] : []),
  ];
  return item;
}

async function pickCase() {
  const choice = await vscode.window.showQuickPick(state.cases.map((c) => ({
    label: c.title, description: `${LEVELS[c.difficulty]}, ${STATUS[c.status][0].toLowerCase()}`,
    number: c.number,
  })), { placeHolder: 'Which case?' });
  return choice?.number;
}

async function openCase(item) {
  const number = item?.number ?? await pickCase();
  if (number === undefined) return;
  const result = await run(['open', String(number)]);
  await refresh();
  const workspace = state.cases.find((c) => c.number === number)?.workspace;
  if (result.code !== 0 || !workspace) {
    vscode.window.showErrorMessage(`Coldcase: ${(result.err || 'could not open that case').trim()}`);
    return;
  }
  await vscode.commands.executeCommand('vscode.openFolder', vscode.Uri.file(workspace), { forceNewWindow: true });
}

async function accuse() {
  const c = current();
  if (!c) return;
  if (c.accused || c.hints) {
    vscode.window.showInformationMessage(c.accused
      ? 'You already accused someone. You get one try per case.'
      : "You've had a hint, so it's too late to accuse anyone.");
    return;
  }
  const choice = await vscode.window.showQuickPick(
    c.suspects.map((label, i) => ({ label, number: i + 1 })),
    { placeHolder: 'Which file has the bug? You get one try, for 20 bonus points' });
  if (choice) await show('Accuse', ['accuse', String(choice.number)]);
}

async function reveal() {
  const yes = 'Show the fix';
  if (await vscode.window.showWarningMessage('Give up on this case?', {
    modal: true, detail: 'You see the original fix, but the case gives no points.',
  }, yes) === yes) await show('Reveal', ['reveal', '--yes']);
}

function activate(context) {
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 10);
  status.command = 'coldcase.cases.focus';
  const commands = {
    scan: () => show('Find cases', ['scan']), refresh, open: openCase, accuse,
    hint: () => show('Hint', ['hint']), solve: () => show('Check my fix', ['solve']), reveal,
  };
  context.subscriptions.push(status, changed,
    vscode.window.registerTreeDataProvider('coldcase.cases', tree),
    vscode.workspace.onDidChangeWorkspaceFolders(refresh),
    vscode.window.onDidChangeWindowState((window) => window.focused && refresh()),
    ...Object.entries(commands).map(([name, action]) =>
      vscode.commands.registerCommand(`coldcase.${name}`, action)));
  return refresh().then(() => ({ tree, state: () => state })); // used by the tests
}

module.exports = { activate, deactivate() {} };
