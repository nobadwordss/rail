#!/usr/bin/env python3
"""Start real, uncredentialed FreeHand in a PTY. No message, model or login.
Default: source checkout from a disposable project. --installed uses PATH's rail
in the current directory (and therefore creates a normal empty app session).
"""
import argparse, errno, fcntl, hashlib, os, pty, re, select, shutil, signal, struct, subprocess, sys, tempfile, termios, time
from pathlib import Path

CLI=Path(__file__).resolve().with_name('rail.mjs')

def probe(argv,cwd):
    pid,fd=pty.fork()
    if pid==0:
        os.chdir(cwd); os.environ.pop('OPENAI_API_KEY',None); os.environ['TERM']='xterm-256color'
        fcntl.ioctl(0,termios.TIOCSWINSZ,struct.pack('HHHH',38,120,0,0)); os.execvp(argv[0],argv)
    buf=b''; end=time.monotonic()+18; declined=False
    try:
        while time.monotonic()<end:
            if not select.select([fd],[],[],.15)[0]: continue
            try: chunk=os.read(fd,65536)
            except OSError as e:
                if e.errno==errno.EIO: break
                raise
            if not chunk: break
            buf+=chunk
            if b'\x1b[6n' in chunk: os.write(fd,b'\x1b[1;1R')
            txt=re.sub(rb'\x1b\[[0-?]*[ -/]*[@-~]',b'',buf)
            if b'Traceback (most recent call last)' in txt: continue
            if not declined and b'Do you trust the files in this folder?' in txt and b'esc cancel' in txt:
                if argv[0]=='rail': raise RuntimeError('An unanswered trust selection belongs to the user; not changing it.')
                os.write(fd,b'\x1b[B\r'); declined=True  # disposable project only: do not trust its files
            if b'Set up Freehand' in txt and b'Continue with ChatGPT' in txt:
                print('PASS: interactive setup selector rendered; no credentials entered and no model call.'); return
        reason='auth.json PermissionError' if b'PermissionError' in buf and b'auth.json' in buf else ('Python traceback' if b'Traceback' in buf else 'no verified setup selector')
        if argv[0]!='rail': print('Disposable project PTY tail:', repr(buf[-1700:]),file=sys.stderr)
        raise RuntimeError(reason)
    finally:
        try: os.kill(pid,signal.SIGTERM)
        except ProcessLookupError: pass
        os.close(fd); os.waitpid(pid,0)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--installed',action='store_true'); opts=parser.parse_args()
    if opts.installed: probe(['rail','freehand'],Path.cwd())
    else:
        with tempfile.TemporaryDirectory(dir=Path.home(),prefix='rail-ui-check-') as d:
            cwd=Path(d).resolve(); subprocess.run(['git','init','-q',str(cwd)],check=True)
            state=Path.home()/'.rail-normal'/hashlib.sha256(os.fsencode(cwd)).hexdigest(); assert not os.path.lexists(state)
            try:
                probe(['node',str(CLI),'freehand'],cwd)
                # Upgrade an existing preview state without losing sessions or project work.
                (state/'.freehand/auth.json').write_bytes(b''); (state/'keep').write_bytes(b'keep')
                probe(['node',str(CLI),'freehand'],cwd); assert (state/'keep').read_bytes()==b'keep'
            finally:
                if state.exists(): shutil.rmtree(state)
