// Resolve the workspace BEFORE starting SRT. Selecting sessions must not widen a running sandbox.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {createInterface} from 'node:readline/promises';
import {assertWorkspace} from './layout.mjs';
import {checkParent} from './config.mjs';

const idPattern = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/;
const metadataLimit = 64 * 1024;
const label = value => String(value).replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, '?');
const missing = error => ['ENOENT', 'ENOTDIR'].includes(error.code);

function gitWorkspace(cwd, home) {
  if (typeof cwd !== 'string' || !path.isAbsolute(cwd) || cwd.includes('\0')) return null;
  try {
    let root = fs.realpathSync(cwd);
    if (!fs.statSync(root).isDirectory()) return null;
    for (;;) {
      const parent = path.dirname(root);
      if (root === parent || root === home) return null;
      try {
        const dotGit = fs.lstatSync(path.join(root, '.git'));
        if (!dotGit.isDirectory() && !dotGit.isFile()) return null;
        assertWorkspace(root, home);
        return root;
      } catch (error) {
        if (!missing(error)) return null;
      }
      root = parent;
    }
  } catch {
    return null;
  }
}

// Use the same metadata FreeHand uses for cwd, but never read transcripts, configs or authentication.
export function sessionCatalog(home) {
  const sessions = path.join(home, '.freehand', 'sessions');
  let dirs;
  try {
    if (fs.realpathSync(sessions) !== sessions) throw Error('Unexpected FreeHand sessions symlink');
    dirs = fs.readdirSync(sessions, {withFileTypes: true});
  } catch (error) {
    if (missing(error)) return {entries: [], names: []};
    throw error;
  }
  // Stock FreeHand matches by prefix. Include all directory names when detecting ambiguity,
  // even those which wouldn't be eligible in the picker.
  const names = dirs.filter(dir => dir.isDirectory() || dir.isSymbolicLink()).map(dir => dir.name);
  const entries = [];
  for (const dir of dirs) {
    if (!dir.isDirectory() || !idPattern.test(dir.name)) continue;
    const file = path.join(sessions, dir.name, 'session.json');
    try {
      const fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
      try {
        const stat = fs.fstatSync(fd);
        if (!stat.isFile() || stat.size > metadataLimit) continue;
        const buf = Buffer.alloc(metadataLimit + 1);
        const length = fs.readSync(fd, buf, 0, buf.length, 0);
        if (length > metadataLimit) continue;
        const meta = JSON.parse(buf.toString('utf8', 0, length));
        if (meta?.id !== dir.name || meta.interactive === false) continue;
        const workspace = gitWorkspace(meta.cwd, home);
        if (!workspace) continue;
        const cwd = fs.realpathSync(meta.cwd);
        const title = typeof meta.title === 'string' && meta.title.trim() ? meta.title : dir.name;
        entries.push({id: dir.name, title, workspace, cwd, updated: stat.mtimeMs});
      } finally {
        fs.closeSync(fd);
      }
    } catch (error) {
      if (!(error instanceof SyntaxError) && !missing(error) && !['ELOOP', 'EACCES', 'EPERM'].includes(error.code)) throw error;
    }
  }
  return {entries: entries.sort((a,b) => b.updated - a.updated || a.id.localeCompare(b.id)), names};
}

export function sessionMatch({entries, names}, prefix) {
  if (!idPattern.test(prefix)) throw Error('Invalid FreeHand session ID.');
  const matches = names.filter(name => name.startsWith(prefix));
  if (matches.length !== 1) throw Error('No unique FreeHand session matches that ID.');
  const entry = entries.find(item => item.id === matches[0]);
  if (!entry) throw Error('The saved FreeHand session has no eligible Git workspace. Use -C with a repository root.');
  return entry;
}

async function selectSession(entries, workspaceOnly) {
  if (!process.stdin.isTTY || !process.stderr.isTTY) {
    throw Error('Selecting a workspace from HOME requires a terminal. Use rail freehand -C REPO [arguments].');
  }
  const rl = createInterface({input: process.stdin, output: process.stderr});
  try {
    console.error(workspaceOnly ? 'Choose a workspace for the sandbox check:' : 'Resume a FreeHand session:');
    for (const [index, item] of entries.entries()) {
      console.error(`  ${index+1}. ${label(item.title).slice(0,120)} [${item.id}]\n     ${label(item.workspace)}`);
    }
    const choice = (await rl.question('Session number (Enter cancels): ')).trim();
    if (!/^[1-9][0-9]*$/.test(choice) || !entries[Number(choice)-1]) throw Error('No session selected.');
    return entries[Number(choice)-1];
  } finally {
    rl.close();
  }
}

export async function freehandTarget(args, {
  home = os.homedir(), cwd = process.cwd(), env = process.env, pick = selectSession,
} = {}) {
  home = fs.realpathSync(home);
  cwd = fs.realpathSync(cwd);
  if (['-C','--cd'].includes(args[0])) {
    if (!args[1] || args[1].startsWith('-')) throw Error('Usage: rail freehand -C REPO [arguments]');
    const target = fs.realpathSync(path.resolve(cwd,args[1]));
    assertWorkspace(target, home);
    return {cwd: target, argv: args.slice(2)};
  }
  if (cwd !== home) return {cwd, argv: args};

  // No home fallback and no automatic broadening. Validate the selected path again after the prompt.
  checkParent(env);
  const doctor = args.length === 1 && args[0] === 'doctor';
  const resume = args[0] === '--resume' && args.length <= 2;
  if (args.length && !doctor && !resume) {
    throw Error('From HOME, select a saved session with rail freehand, or use rail freehand -C REPO [arguments].');
  }
  const catalog = sessionCatalog(home);
  const explicit = resume && args.length === 2;
  const choices = explicit ? [sessionMatch(catalog, args[1])] :
    catalog.entries.filter(entry => catalog.names.filter(name => name.startsWith(entry.id)).length === 1);
  if (!choices.length) throw Error('No saved FreeHand session with a Git workspace. Run rail freehand -C REPO first.');
  const selected = await pick(choices, doctor);
  if (!choices.includes(selected)) throw Error('No session selected.');
  const fresh = sessionMatch(sessionCatalog(home), selected.id);
  if (fresh.workspace !== selected.workspace || fresh.cwd !== selected.cwd) {
    throw Error('Saved workspace changed during selection; run rail freehand again.');
  }
  console.error(`Rail workspace: ${label(fresh.workspace)}`);
  return {cwd:fresh.workspace, sessionCwd:fresh.cwd, argv:doctor ? ['doctor'] : ['--resume',fresh.id]};
}
