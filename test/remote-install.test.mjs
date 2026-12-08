import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, readlinkSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const bootstrap = join(root, 'get-rail.sh');
const skip = process.platform !== 'linux' || process.getuid?.() === 0 || !existsSync(bootstrap);
const sha = 'a'.repeat(40);
const run = (cmd, args, options = {}) => spawnSync(cmd, args, {encoding: 'utf8', ...options});

function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), 'rail-curl-test-'));
  t.after(() => rmSync(dir, {recursive: true, force: true}));
  const staging = join(dir, 'rail-source');
  const home = join(dir, 'home');
  const tmp = join(dir, 'tmp');
  const bin = join(dir, 'bin');
  for (const p of [staging, home, tmp, bin]) mkdirSync(p);
  cpSync(join(root, 'install.sh'), join(staging, 'install.sh'));
  cpSync(join(root, 'src'), join(staging, 'src'), {recursive: true});
  const archive = join(dir, 'fixture.tar.gz');
  const tar = run('tar', ['-czf', archive, '-C', dir, 'rail-source']);
  assert.equal(tar.status, 0, tar.stderr);
  const log = join(dir, 'curl.log');
  writeFileSync(join(bin, 'curl'), `#!/bin/bash
set -eu
printf '%s\\n' "$@" >> "$RAIL_TEST_LOG"
if [[ \${RAIL_TEST_FAIL:-} == yes ]]; then exit 22; fi
while (( $# )); do
  if [[ $1 == --output ]]; then cp -- "$RAIL_TEST_ARCHIVE" "$2"; exit 0; fi
  shift
done
exit 1
`, {mode: 0o700});
  return {
    launcher: join(home, '.local/bin/rail'), log, tmp,
    env: {...process.env, HOME: home, TMPDIR: tmp, PATH: `${bin}:${process.env.PATH}`,
      RAIL_TEST_ARCHIVE: archive, RAIL_TEST_LOG: log},
  };
}

test('streamed installer downloads the official archive and installs twice without a clone', {skip}, t => {
  const f = fixture(t);
  const script = readFileSync(bootstrap);
  const defaultRun = run('bash', [], {input: script, env: f.env});
  assert.equal(defaultRun.status, 0, defaultRun.stderr);
  assert.match(readFileSync(f.log, 'utf8'), /https:\/\/codeload\.github\.com\/nobadwordss\/rail\/tar\.gz\/refs\/heads\/main\n/);
  const link = readlinkSync(f.launcher);
  const pinned = run('bash', ['-s', '--', '--commit', sha], {input: script, env: f.env});
  assert.equal(pinned.status, 0, pinned.stderr);
  assert.ok(readFileSync(f.log, 'utf8').includes(`/tar.gz/${sha}\n`));
  assert.equal(readlinkSync(f.launcher), link);
  assert.match(run(f.launcher, ['--help'], {env: f.env}).stdout, /rail freehand/);
  assert.deepEqual(readdirSync(f.tmp), []);
});

test('invalid pins and incomplete script streams do not start a download', {skip}, t => {
  const f = fixture(t);
  assert.equal(run('bash', [bootstrap, '--commit', 'main'], {env: f.env}).status, 2);
  const partial = readFileSync(bootstrap, 'utf8').split('\n').slice(0, -2).join('\n');
  assert.equal(run('bash', [], {input: partial, env: f.env}).status, 0);
  assert.equal(existsSync(f.log), false);
  assert.equal(existsSync(f.launcher), false);
});

test('download and archive failures clean up without leaving a launcher', {skip}, t => {
  const f = fixture(t);
  assert.equal(run('bash', [bootstrap], {env: {...f.env, RAIL_TEST_FAIL: 'yes'}}).status, 22);
  writeFileSync(f.env.RAIL_TEST_ARCHIVE, 'not an archive');
  assert.notEqual(run('bash', [bootstrap], {env: f.env}).status, 0);
  assert.equal(existsSync(f.launcher), false);
  assert.deepEqual(readdirSync(f.tmp), []);
});
