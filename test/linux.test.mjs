import {mkdtempSync, rmSync, statSync} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import assert from 'node:assert/strict';
import {runtimeRoot, systemTool} from '../src/linux.mjs';

test('headless runtime path is private and stable across control commands', () => {
  const home = mkdtempSync(path.join(os.tmpdir(), 'srt-runtime-'));
  try {
    const fallback = runtimeRoot(home, 123, '', path.join(home,'no-logind'));
    assert.equal(statSync(fallback).mode & 0o777, 0o700);
    assert.equal(runtimeRoot(home, 123, '', path.join(home,'no-logind')), fallback);
    assert.equal(runtimeRoot(home, 123, '/xdg-runtime'), '/xdg-runtime');
    assert.throws(() => runtimeRoot(home, 123, './relative'));
  } finally {
    rmSync(home, {recursive:true, force:true});
  }
});

test('system shell lookup is independent of ambient PATH', () => {
  assert.ok(path.isAbsolute(systemTool('sh')));
  assert.equal(systemTool('srt-nonexistent-executable', true), null);
  assert.throws(() => systemTool('srt-nonexistent-executable'));
});
