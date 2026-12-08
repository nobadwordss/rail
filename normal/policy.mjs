import {isIP} from 'node:net';

// SRT's resolved-address guard checks the actual address when it dials. This
// callback selects DNS names, not IP literals, and never asks the operator.
export function publicTLS({host,port}) {
  if (port !== 443 || typeof host !== 'string' || host.length > 253) return false;
  const name = host.toLowerCase();
  if (isIP(name) || !/^(?:[a-z\d](?:[a-z\d-]{0,61}[a-z\d])?\.)+[a-z]{2,63}$/.test(name)) return false;
  return !/(?:^|\.)(?:localhost|local|internal|lan|home\.arpa)$/.test(name);
}
