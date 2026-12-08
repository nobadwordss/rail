import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, mkdtempSync, readFileSync, readlinkSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {githubReadArgs} from '../src/github-read.mjs';

const root = fileURLToPath(new URL('..', import.meta.url));
const entry = join(root, 'src/launch.mjs');
const run = (cmd, args, options = {}) => spawnSync(cmd, args, {encoding: 'utf8', ...options});
function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), 'rail-test-'));
  t.after(() => rmSync(dir, {recursive: true, force: true}));
  return dir;
}

test('only rail freehand starts the FreeHand route', () => {
  const help = run(process.execPath, [entry, '--help']);
  assert.equal(help.status, 0, help.stderr);
  assert.match(help.stdout, /rail freehand/);
  assert.notEqual(run(process.execPath, [entry, '--resume', 'test']).status, 0);
  const old = run('/bin/bash', ['-c', 'source "$1"; srt freehand --version', '_', join(root, 'src/srt.bash')]);
  assert.equal(old.status, 2);
  assert.match(old.stderr, /Use rail freehand/);
});

test('installer migrates only Rail-managed links and is idempotent', t => {
  const home = fixture(t);
  const env = {...process.env, HOME: home, PATH: `${join(home, '.local/bin')}:${process.env.PATH}`};
  const legacy = join(home, '.local/bin/freehand-srt');
  const rail = join(home, '.local/bin/rail');
  mkdirSync(join(home, '.local/bin'), {recursive: true});
  symlinkSync(join(home, '.local/lib/freehand-srt/current/launch.mjs'), legacy);
  for (let i = 0; i < 2; i++) {
    const result = run('/bin/bash', [join(root, 'install.sh')], {env});
    assert.equal(result.status, 0, result.stderr);
  }
  assert.equal(readlinkSync(rail), join(home, '.local/lib/freehand-srt/current/launch.mjs'));
  assert.equal(existsSync(legacy), false);
  assert.match(run(rail, ['--help'], {env}).stdout, /rail freehand/);

  writeFileSync(legacy, 'unmanaged');
  const kept = run('/bin/bash', [join(root, 'install.sh')], {env});
  assert.equal(kept.status, 0, kept.stderr);
  assert.equal(existsSync(legacy), true);
  rmSync(rail);
  writeFileSync(rail, 'different tool');
  const conflict = run('/bin/bash', [join(root, 'install.sh')], {env});
  assert.equal(conflict.status, 1);
  assert.match(conflict.stderr, /Unmanaged executable/);
});

test('rail review shows staged and unstaged changes without changing the index', t => {
  const cwd = fixture(t);
  const git = (...args) => {
    const result = run('git', args, {cwd});
    assert.equal(result.status, 0, result.stderr);
    return result.stdout;
  };
  git('init', '-q');
  writeFileSync(join(cwd, 'tracked'), 'staged\n');
  git('add', 'tracked');
  writeFileSync(join(cwd, 'tracked'), 'unstaged\n');
  writeFileSync(join(cwd, 'new-file'), 'untracked\n');
  const before = git('status', '--porcelain');
  const index = readFileSync(join(cwd, '.git/index'));
  const result = run(process.execPath, [entry, 'review'], {cwd});
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /\?\? new-file/);
  assert.match(result.stdout, /\+unstaged/);
  assert.match(result.stdout, /\+staged/);
  assert.deepEqual(readFileSync(join(cwd, '.git/index')), index);
  assert.equal(git('status', '--porcelain'), before);
});

test('GitHub handoff permits only a fixed GET for the explicitly named issue or PR', () => {
  for (const [kind, endpoint] of [['issue', 'issues'], ['pr', 'pulls']]) {
    assert.deepEqual(githubReadArgs([kind, 'owner/repo', '42']).slice(0, 6), [
      'api', '--hostname', 'github.com', '--method', 'GET', `repos/owner/repo/${endpoint}/42`,
    ]);
  }
  for (const args of [
    ['edit', 'owner/repo', '42'],
    ['issue', 'https://github.com/owner/repo', '42'],
    ['pr', 'owner/repo', '42', '--method=POST'],
    ['pr', 'owner/repo', '42?token=fixture'],
    ['issue', 'owner/..', '42'],
    ['issue', 'owner/-flag', '--header'],
    ['issue', 'owner/repo'],
  ]) assert.throws(() => githubReadArgs(args), /Usage:/);
});
