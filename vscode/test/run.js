// Plays a case in a real VS Code. Needs git, pytest and @vscode/test-electron.
//   node vscode/test/run.js "python3 -m coldcase"   (the default is `coldcase`)
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { runTests } = require('@vscode/test-electron');

const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'cc-')));
const repo = path.join(home, 'shop');
const cli = process.argv[2] || 'coldcase';
const env = { ...process.env, HOME: home, USERPROFILE: home };
const sh = (line, cwd = repo) => execFileSync(line, { cwd, env, shell: true, encoding: 'utf8' });
const git = 'git -c user.name=t -c user.email=t@example.com';

function commit(message, files) {
  for (const [name, text] of Object.entries(files)) fs.writeFileSync(path.join(repo, name), text);
  sh('git add -A');
  sh(`${git} commit -q -m "${message}"`);
}

async function main() {
  fs.mkdirSync(repo);
  sh('git init -q');
  const buggy = 'def add_tax(price):\n    return price + 20\n';
  const fixed = 'def add_tax(price):\n    return price * 1.2\n';
  commit('Initial', { 'shop.py': buggy, 'till.py': '', 'test_shop.py': '' });
  commit('Fix wrong total', {
    'shop.py': fixed,
    'test_shop.py': 'from shop import add_tax\n\ndef test_percentage():\n    assert add_tax(200) == 240\n',
  });
  sh(`${cli} scan`);
  sh(`${cli} open 1`);
  const list = JSON.parse(sh(`${cli} list --json`));
  // Only Coldcase gets the pretend home folder. Without its real one, VS Code
  // can stop to ask about the keychain on macOS.
  const windows = process.platform === 'win32';
  const bin = path.join(home, windows ? 'cc.cmd' : 'cc');
  fs.writeFileSync(bin, windows
    ? `@set "USERPROFILE=${home}"\r\n@${cli} %*\r\n`
    : `#!/bin/sh\nHOME='${home}' exec ${cli} "$@"\n`, { mode: 0o755 });
  const data = path.join(home, 'data');
  fs.mkdirSync(path.join(data, 'User'), { recursive: true });
  fs.writeFileSync(path.join(data, 'User', 'settings.json'), JSON.stringify({ 'coldcase.path': bin }));

  for (const [where, folder] of [['project', repo], ['case', list.cases[0].workspace]]) {
    await runTests({
      extensionDevelopmentPath: path.resolve(__dirname, '..'),
      extensionTestsPath: path.join(__dirname, 'suite.js'),
      extensionTestsEnv: { WHERE: where, FIXED: fixed },
      launchArgs: [folder, '--user-data-dir', data, '--disable-extensions', '--disable-workspace-trust',
        '--disable-gpu', '--use-inmemory-secretstorage', ...(process.platform === 'linux' ? ['--no-sandbox'] : [])],
      ...(process.env.VSCODE_BIN ? { vscodeExecutablePath: process.env.VSCODE_BIN } : {}),
    });
  }
  console.log('VS Code extension: all good');
}

setTimeout(() => {
  console.error('VS Code took too long');
  process.exit(1);
}, 4 * 60 * 1000).unref();
main().catch((error) => { console.error(error); process.exit(1); });
