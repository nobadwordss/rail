import test from 'node:test';
import assert from 'node:assert/strict';
import { publicTLS } from './policy.mjs';

test('ordinary public names on 443, never raw addresses, private names or other ports', () => {
  for (const host of ['docs.python.org','never-seen-before.example','registry.npmjs.org']) assert.equal(publicTLS({host,port:443}),true);
  for (const host of ['localhost','x.localhost','printer.local','10.0.0.1','[::1]','169.254.169.254','localhost.','127.1','0x7f000001','foo.internal','x/y.example']) assert.equal(publicTLS({host,port:443}),false,host);
  assert.equal(publicTLS({host:'docs.python.org',port:80}),false);
});
