// Loaded once by Node before Pi. Keep the signing channel and model credential
// in this process. A shell tool never receives them via argv or its environment.
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import {setTimeout as delay} from 'node:timers/promises';
import {candidate, mac} from './review.mjs';

const boot = Number(process.env.SRT_PI_BOOT);
const wire = Number(process.env.SRT_PI_WIRE);
if (!Number.isInteger(boot) || boot < 32 || !(wire >= 32)) throw Error('Missing sandbox bootstrap');
const data = fs.readFileSync(boot);
fs.closeSync(boot);
delete process.env.SRT_PI_BOOT;
delete process.env.SRT_PI_WIRE;
const key = data.subarray(0, 32);
const token = data.subarray(32).toString();
if (!token) throw Error('Pi requires a model credential');
const {ProxyAgent, request} = createRequire(process.env.SRT_PI_ENTRY)('undici');
const reply = path.join(path.dirname(process.env.FH_SRT_STATUS), 'review-reply');
let sequence = 0;
let active = false;
function emit(fields) {
  const seq = ++sequence;
  const body = Buffer.from(JSON.stringify({seq,...fields})).toString('base64');
  const bytes = Buffer.from(`FH2 ${mac(key,body)} ${body}\n`);
  for (let offset=0; offset<bytes.length;) offset += fs.writeSync(wire,bytes,offset);
  return seq;
}

async function lookup(url, message, signal) {
  const command = 'srt_read ' + url;
  if (!candidate(command)) throw Error('Expected a plain public HTTPS URL without query, credentials or port.');
  if (active) throw Error('Another reviewed lookup is in progress.');
  active = true;
  let seq, proxy;
  try {
    seq = emit({op:'read',command,message});
    const timeout = AbortSignal.timeout(19000);
    const cancel = signal ? AbortSignal.any([timeout,signal]) : timeout;
    let verdict;
    for (;;) {
      cancel.throwIfAborted();
      try { verdict = JSON.parse(fs.readFileSync(reply,'utf8')); }
      catch (error) { if (error.code !== 'ENOENT') throw error; }
      if (verdict?.seq === seq) break;
      await delay(50,undefined,{signal:cancel});
    }
    if (!['allow','rule'].includes(verdict.decision)) throw Error(verdict.reason || 'Lookup denied');
    const endpoint = new URL(process.env.HTTPS_PROXY);
    if (verdict.decision === 'allow') endpoint.username = 'srt.' + Buffer.from(mac(key,'lease:'+seq)).toString('base64');
    proxy = new ProxyAgent(endpoint.href);
    const response = await request(url,{method:'GET',dispatcher:proxy,signal:cancel,maxRedirections:0});
    if (response.statusCode !== 200) throw Error('Lookup returned HTTP '+response.statusCode);
    const chunks = [];
    let remaining = 40000;
    for await (const chunk of response.body) {
      chunks.push(chunk.subarray(0,remaining));
      remaining -= chunks.at(-1).length;
      if (!remaining) break;
    }
    return Buffer.concat(chunks).toString('utf8');
  } finally {
    if (seq) emit({op:'end',call:seq});
    active = false;
    if (proxy) await proxy.destroy();
  }
}

// Pi can inspect and log its own provider configuration. Give it an opaque
// placeholder and attach the actual credential only on this exact model route.
const requirePi = createRequire(process.env.SRT_PI_ENTRY);
const responses = requirePi.resolve.paths('@earendil-works/pi-ai')
  .map(dir => path.join(dir,'@earendil-works/pi-ai/dist/api/openai-responses.js'))
  .find(file => fs.existsSync(file));
if (!responses) throw Error('Pi Responses implementation unavailable');
const {streamSimple} = await import(pathToFileURL(responses));
const credential = (token.startsWith('sk-') ? 'sk-' : '') + mac(key,'pi-model');
function modelFetch(input, init) {
  const url = new URL(input instanceof Request ? input.url : input);
  if (url.href !== 'https://api.openai.com/v1/responses' || (init?.method ?? input?.method) !== 'POST') {
    throw Error('Pi model credential is restricted to the OpenAI Responses endpoint');
  }
  const headers = new Headers(init?.headers ?? input?.headers);
  headers.set('authorization','Bearer ' + token);
  return fetch(input,{...init,headers,redirect:'error'});
}

function switchSession(id) {
  if (id !== 'new' && !/^[0-9a-f-]{36}$/.test(id)) throw Error('Invalid Pi session ID');
  fs.writeSync(wire, `PI-SWITCH ${id} ${mac(key,'pi-switch:'+id)}\n`);
  process.exit(75);
}
// Pi loads explicit extensions with its own module loader. Bind exactly once
// and remove the handoff before the first input or tool call.
globalThis.__srtBindPi = pi => {
  delete globalThis.__srtBindPi;
  pi.registerProvider('openai',{
    apiKey:credential, baseUrl:'https://api.openai.com/v1', api:'openai-responses',
    streamSimple:(model,context,options) => streamSimple(model,context,{...options,apiKey:credential,fetch:modelFetch})
  });
  return {lookup,switchSession};
};
