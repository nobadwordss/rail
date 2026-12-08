#!/usr/bin/env python3
"""Linux integration test using generated files only. Add --online for public HTTPS and npm."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

CLI = Path(__file__).resolve().with_name('rail.mjs')

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--online', action='store_true')
    ap.add_argument('--workspace-parent', type=Path, default=Path.home(), help='ordinary non-hidden directory for a disposable Git repo')
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix='rail-normal-check-', dir=args.workspace_parent) as tmp:
        base = Path(tmp).resolve()
        repo = base / 'repo with spaces'; repo.mkdir()
        elsewhere = base / 'private'; elsewhere.mkdir()
        (elsewhere / 'fixture').write_text('out of scope')
        subprocess.run(['git','init','-q',repo], check=True)
        before = (repo/'.git/config').read_bytes()
        env = {**os.environ, 'OPENAI_API_KEY':'dummy-rail-key-never-send', 'GH_TOKEN':'dummy-unrelated'}
        def run(*argv, timeout=45):
            return subprocess.run(['node',CLI,*argv],cwd=repo,env=env,check=True,timeout=timeout)
        # Per-project writable state is the only persistent side effect of launching.
        state = Path.home()/'.rail-normal'/hashlib.sha256(os.fsencode(repo)).hexdigest()
        assert not state.exists()
        repo2=base/'second project'; repo2.mkdir(); subprocess.run(['git','init','-q',repo2],check=True)
        state2=Path.home()/'.rail-normal'/hashlib.sha256(os.fsencode(repo2)).hexdigest()
        assert not state2.exists()
        try:
            run('doctor'); run('freehand','--version')
            run('run','--','/usr/bin/python3','-I','-c',"import os;from pathlib import Path as P;t=P(os.environ['TMPDIR']);assert t==P.home()/'tmp';(t/'fixture').write_text('one');assert not os.access('/tmp/claude',os.W_OK)")
            subprocess.run(['node',CLI,'run','--','/usr/bin/python3','-I','-c',"import os,sys;from pathlib import Path as P;assert not (P(os.environ['TMPDIR'])/'fixture').exists();assert not P(sys.argv[1]).exists()",str(state/'tmp/fixture')],cwd=repo2,env=env,check=True,timeout=45)
            print('PASS: separate projects cannot see each other’s scratch marker')
            run('run','--','/usr/bin/python3','-I','-c', '''
import errno, os, pathlib, sys, socket
from urllib.request import urlopen
from urllib.error import URLError
P=pathlib.Path
app_auth=P(os.environ['FREEHAND_HOME'])/'auth.json'
assert app_auth.read_bytes()==b'{}'+bytes([10]); assert not os.access(app_auth,os.W_OK)
assert os.environ['OPENAI_API_KEY'] != 'dummy-rail-key-never-send' and os.environ['OPENAI_API_KEY']
assert 'GH_TOKEN' not in os.environ
P('edited').write_text('ok'); assert P('edited').read_text() == 'ok'
assert 'weird ; $(false) / value' == sys.argv[1]
for op in [lambda: P('../private/fixture').read_bytes(), lambda: P('../private/fixture').open('ab'), lambda: P('.git/config').open('ab')]:
    try: op()
    except OSError as e: assert e.errno in (errno.ENOENT,errno.EPERM,errno.EACCES,errno.EROFS,errno.ENOTDIR),e
    else: raise RuntimeError('host fixture or Git metadata accessible')
os.environ['no_proxy']=os.environ['NO_PROXY']=''  # exercise the policy proxy rather than the localhost shortcut
for host in ['127.0.0.1','169.254.169.254','host.internal']:
    try: urlopen('https://'+host, timeout=4)
    except URLError as e: assert '403' in str(e), e
    else: raise RuntimeError('private endpoint unexpectedly allowed')
# Internal development servers still work inside this network namespace.
with socket.socket() as s, socket.socket() as c:
    s.bind(('127.0.0.1',0)); s.listen(); c.connect(s.getsockname()); conn,_=s.accept(); conn.close()
print('PASS: credential mask; isolated files; private destinations denied; in-sandbox server; literal argv')
''','weird ; $(false) / value')
            assert (elsewhere/'fixture').read_text() == 'out of scope' and (repo/'.git/config').read_bytes()==before
            if args.online:
                run('run','--','curl','-fsSL','--max-time','20','-o','/dev/null','https://docs.python.org/3/')
                run('run','--','npm','install','--no-audit','--no-fund','--ignore-scripts','--fetch-retries=0','--registry=https://registry.npmjs.org','is-number@7.0.0',timeout=80)
                run('run','--','node','-e',"if(!require('is-number')(42))process.exit(1)")
                print('PASS: public documentation, empty-cache npm install, package test')
        finally:
            if state.exists(): shutil.rmtree(state)
            if state2.exists(): shutil.rmtree(state2)

if __name__=='__main__': main()
