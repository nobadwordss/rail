import {isIP} from 'node:net';
import {domainToASCII} from 'node:url';

export const privateNets = ['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10','fc00::/7','64:ff9b:1::/48'];
export const modelHosts = ['api.openai.com','auth.openai.com'];
export const UNKNOWN = 'No session grant for this destination. For a public document use a reviewed read; only the host operator can grant general access.';
const BLOCK = 'IP literals, local destinations, or invalid destinations cannot be approved.';
export function endpoint(raw, port) {
  if (typeof raw !== 'string' || raw.length > 254 || /[\s\x00-\x1f/@:%?#\\\[\]]/u.test(raw) || !Number.isInteger(port) || port < 1 || port > 65535) return null;
  const host = domainToASCII(raw).toLowerCase().replace(/\.$/,'');
  if (!host.includes('.') || host.length > 253 || isIP(host) || /\.(localhost|local|internal|home\.arpa)$/.test(host) ||
      !host.split('.').every(s => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s))) return null;
  return {host, key:`${host}:${port}`};
}
export class Policy {
  constructor({audit,notice,report,trusted=[]}) {
    Object.assign(this,{audit,notice,report}); this.allowed = new Set(trusted); this.pending = new Set(); this.refused = new Set(); this.count = 0;
  }
  human(key,allow) {
    if (allow && !this.pending.has(key)) return false;
    // An operator may revoke a dynamic grant before it expires, even when a
    // protected action never appeared in the generic proxy pending queue.
    if (!allow) {
      const [host,port]=String(key).split(':');
      if (endpoint(host,Number(port))?.key!==key || modelHosts.includes(host) ||
          (this.refused.size>=4096 && !this.refused.has(key))) return false;
      this.allowed.delete(key);
    }
    this.pending.delete(key);
    if (allow) this.allowed.add(key); else this.refused.add(key);
    this.audit(key.split(':')[0],'human',allow?'allow':'deny'); this.count=0; return true;
  }
  ask = async ({host,port}) => {
    const e = endpoint(host,port);
    if (!e) {this.report('blocked',BLOCK); return {allow:false,reason:BLOCK};}
    if (this.allowed.has(e.key)) {this.audit(e.host,'rule','allow'); this.count=0; return true;}
    const manual = this.refused.has(e.key);
    const reason = manual ? 'The user denied this destination for this launch.' : UNKNOWN;
    if (!manual && !this.pending.has(e.key) && this.pending.size+this.refused.size+this.allowed.size < 4096) {
      this.pending.add(e.key); this.audit(e.host,'rule','deny');
      if (++this.count === 3) this.notice();
    }
    this.report(e.key,reason); return {allow:false,reason};
  }
}
