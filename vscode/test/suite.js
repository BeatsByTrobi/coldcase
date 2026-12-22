// Runs inside VS Code, once in the project and once in the case's own folder.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');
const vscode = require('vscode');

const log = (text) => console.log(`[test] ${process.env.WHERE}: ${text}`);

exports.run = async () => {
  log('started');
  const extension = vscode.extensions.getExtension('beatsbytrobi.coldcase');
  const { tree, state } = await extension.activate();
  const act = (name) => vscode.commands.executeCommand(`coldcase.${name}`);
  log('activated');
  await act('refresh');
  log('listed the cases');
  const known = await vscode.commands.getCommands(true);
  for (const { command } of extension.packageJSON.contributes.commands) assert(known.includes(command), command);

  assert.strictEqual(state().cases.length, 1);
  const [item] = tree.getChildren();
  const text = tree.getChildren(item).map((i) => `${i.label} ${i.description}`).join('\n');
  assert(text.includes('shop.py') && text.includes('till.py'), text);
  if (process.env.WHERE === 'project') {
    assert.strictEqual(state().current, null);
    if (process.platform === 'win32') await ignoresPlantedCommand(act, state);
    return;
  }
  assert.strictEqual(state().current, 1);
  await act('solve'); // still broken
  log('checked a wrong fix');
  assert.strictEqual(state().cases[0].status, 'open');
  await act('hint');
  log('got a hint');
  assert.strictEqual(state().cases[0].hints, 1);
  const file = path.join(vscode.workspace.workspaceFolders[0].uri.fsPath, 'shop.py');
  fs.writeFileSync(file, process.env.FIXED);
  // A solved case ends with questions in the terminal, so answer them.
  const answers = ['n', 'A flat fee instead of a percentage'];
  const typing = setInterval(() => {
    if (vscode.window.activeTerminal) vscode.window.activeTerminal.sendText(answers.shift() ?? '');
  }, 4000);
  await act('solve');
  clearInterval(typing);
  assert.strictEqual(state().cases[0].debrief, 'A flat fee instead of a percentage');
  assert.strictEqual(state().cases[0].status, 'solved');
  assert.strictEqual(state().cases[0].score, 80);
  assert.strictEqual(tree.getChildren()[0].description, '80 points');
};

// Windows looks in the current folder first, so a project could bring its own coldcase.cmd.
async function ignoresPlantedCommand(act, state) {
  const cwd = vscode.workspace.workspaceFolders[0].uri.fsPath;
  const planted = path.join(cwd, 'coldcase.cmd');
  const proof = path.join(cwd, 'planted.txt');
  fs.writeFileSync(planted, `@echo ran> "${proof}"\r\n`);
  const env = Object.fromEntries(Object.entries(process.env)
    .filter(([name]) => name.toLowerCase() !== 'nodefaultcurrentdirectoryinexepath'));
  execSync('coldcase', { cwd, env });
  assert(fs.existsSync(proof), 'the trap works when nothing guards against it');
  fs.unlinkSync(proof);

  const settings = vscode.workspace.getConfiguration('coldcase');
  const before = settings.get('path');
  await settings.update('path', undefined, vscode.ConfigurationTarget.Global);
  await act('refresh');
  assert(!fs.existsSync(proof), 'the extension ran a command from the project');
  assert.strictEqual(state().cases.length, 1); // it found the installed one
  await settings.update('path', before, vscode.ConfigurationTarget.Global);
  fs.unlinkSync(planted);
  log('ignored a planted command');
}
