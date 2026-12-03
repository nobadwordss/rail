import {createHmac, timingSafeEqual} from 'node:crypto';

// Frames share a pipe with bootstrap diagnostics. Ignore oversized lines and
// never log the pipe: signed review frames can contain user messages.
export function readControlFrames(stream, receive) {
  let buffer = '';
  let discard = false;
  stream.setEncoding('utf8').on('data', chunk => {
    for (const part of chunk.split(/(?<=\n)/)) {
      if (!discard && buffer.length + part.length > 16384) {
        buffer = '';
        discard = true;
      }
      if (!discard) buffer += part;
      if (part.endsWith('\n')) {
        if (!discard) receive(buffer.trimEnd());
        buffer = '';
        discard = false;
      }
    }
  });
}

export function resumeSelection(line, key) {
  const match = /^FH-RESUME (\d{8}-\d{6}-[a-f0-9]+) ([0-9a-f]{64})$/.exec(line);
  if (!match) return null;
  const expected = createHmac('sha256', key).update('resume:' + match[1]).digest();
  return timingSafeEqual(expected, Buffer.from(match[2], 'hex')) ? match[1] : null;
}

export const mac = (key,text) => createHmac('sha256',key).update(text).digest('hex');

export function reviewFrame(line,key) {
  if (typeof line !== 'string' || line.length > 16384) return null;
  const m = /^FH2 ([0-9a-f]{64}) ([A-Za-z0-9+/=]+)$/.exec(line);
  if (!m || !timingSafeEqual(Buffer.from(m[1],'hex'),Buffer.from(mac(key,m[2]),'hex'))) return null;
  try {
    const frame=JSON.parse(Buffer.from(m[2],'base64').toString());
    return Number.isSafeInteger(frame?.seq) && frame.seq>0 ? frame : null;
  } catch { return null; }
}
