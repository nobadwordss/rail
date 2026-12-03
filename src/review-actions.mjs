// Wire spellings are accepted only at this boundary. The reviewer never receives shell text.
import {endpoint} from './policy.mjs';
const sensitive=/(?:sk-[\w-]{8}|gh[pousr]_|github_pat_|eyJ[\w-]{12}|-----BEGIN|\b(?:bearer|token|password|api[_ -]?key|authorization|cookie|secret)\s*[:= ]\s*\S|[\w+/=-]{48,})/i;
export function usableEvidence(text) {
  return typeof text==='string' && text.trim().length>0 && text.length<=2048 && !sensitive.test(text) && !/[\x00-\x08\x0b-\x1f\x7f]/.test(text);
}
export function publicRead(command) {
  if (typeof command!=='string' || command.length>640) return null;
  const m=/^(?:fh-read |srt_read |(?:\/usr\/bin\/)?curl (?:-fsS )?)(https:\/\/[A-Za-z\d.-]+(?:\/[A-Za-z\d_/.~-]*)?)$/.exec(command);
  if (!m || m[0]!==command || sensitive.test(m[1]) || /\/\.{1,2}(?:\/|$)/.test(m[1])) return null;
  let url; try { url=new URL(m[1]); } catch { return null; }
  const dest=endpoint(url.hostname,443);
  return dest && {...dest,action:{kind:'public-read',url:m[1],method:'GET',credentials:'omit',redirect:'error'}};
}
export function publishAction(t) {
  if (!t || typeof t.url!=='string' || !/^https:\/\/github\.com\/[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9_.-]{1,100}$/.test(t.url) ||
      /[\r\n]/.test(t.url) || ['.','..','.git'].includes(t.url.split('/').at(-1)) ||
      typeof t.branch!=='string' || !/^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$/.test(t.branch) || /[\r\n]|\.\.|\/$|\.$/.test(t.branch) ||
      t.branch.split('/').some(s=>!s || s.startsWith('.') || s.endsWith('.lock')) ||
      typeof t.oid!=='string' || !/^[0-9a-f]{40}$/.test(t.oid) || t.oid.length!==40) return null;
  return {...endpoint('github.com',443),action:{kind:'publish',url:t.url,branch:t.branch,oid:t.oid}};
}
