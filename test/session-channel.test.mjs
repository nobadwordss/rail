import {createHmac} from 'node:crypto';
import {PassThrough} from 'node:stream';
import assert from 'node:assert/strict';
import test from 'node:test';
import {readControlFrames, resumeSelection} from '../src/session-channel.mjs';

test('a resume selection belongs to one launch and survives fragmented terminal output', () => {
  const id = '20261203-120000-abcdef';
  const key = Buffer.alloc(32, 1);
  const mac = createHmac('sha256',key).update('resume:'+id).digest('hex');
  const frame = `FH-RESUME ${id} ${mac}`;
  const frames = [];
  const stream = new PassThrough();
  readControlFrames(stream, line => frames.push(line));
  stream.write('x'.repeat(17000) + '\n' + frame.slice(0, 10));
  stream.end(frame.slice(10) + '\n');
  assert.deepEqual(frames, [frame]);
  assert.equal(resumeSelection(frame,key), id);
  assert.equal(resumeSelection(frame,Buffer.alloc(32,2)), null);
  assert.equal(resumeSelection(frame.replace('abcdef','abcdee'),key), null);
});
