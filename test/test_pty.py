import errno
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import sys
import time
import tty
import unittest

SRC=(Path(__file__).resolve().parents[1] / 'src')
sys.path.insert(0,str(SRC))
from pty_bridge import Paste,START,END,LIMIT,Display

class RelayTests(unittest.TestCase):
    def test_chunks(self):
        detector=Paste(); data='https://github.com/o/r?secret=X'.encode()
        self.assertEqual(detector.feed(data+b'\r'),[])
        events=[]
        for byte in START+data+END:
            events.extend(detector.feed(bytes([byte])))
        self.assertEqual(events,[('github.com',443)])  # no Enter; never send path/query
        self.assertEqual(detector.feed(START+b'A'*(LIMIT+1)+b' https://bad.example'+END),[])
        self.assertEqual(detector.feed(START+b'https://user:pass@bad.example'+END),[])
        self.assertEqual(detector.feed(START+b'https://a.example/?redirect=https://b.example/'+END),[('a.example',443)])
    def test_display(self):
        d=Display(); inp='한'.encode()+b'\x1b]52;c;payload\x07\x1b[21t\x1bPstring\x1b\\\x1b[31mred\x1b[?2004h'
        self.assertEqual(b''.join(d.feed(bytes([v])) for v in inp),'한'.encode()+b'\x1b[31mred\x1b[?2004h')
    def test_real_relay(self):
        self.relay(False)
    def test_review_stdio_through_pty(self):
        self.relay(True)
    def relay(self, review):
        # PTY pair simulates Ptyxis. Another PTY inside the real relay runs a fake TUI.
        # No network, privilege changes, or host sandbox required.
        import shlex
        master,slave=os.openpty(); er,ew=os.pipe(); ar,aw=os.pipe()
        program="import os,tty; tty.setraw(0); os.write(1,b'\\x1b[200~https://output.example\\x1b[201~READY'); b=b''\nwhile b'FINISH' not in b: b+=os.read(0,8192)\nos.write(1,b'DONE')"
        if review:
            kr,kw=os.pipe(); wr,ww=os.pipe(); os.write(kw,b'X'*32);os.close(kw)
            program="import os; assert os.read(0,32)==b'X'*32; os.write(2,b'SIGNED_CHANNEL_TEST\\n');os.dup2(1,0);os.dup2(1,2);"+program
        pid=os.fork()
        if not pid:
            os.setsid()
            for dst in [0,1,2]: os.dup2(slave,dst)
            os.dup2(ew,3);os.dup2(ar,4)
            if review:
                os.environ['FH_SESSION_CHANNEL']='1';os.dup2(kr,5);os.dup2(ww,6)
            os.closerange(7 if review else 5,os.sysconf('SC_OPEN_MAX'))
            os.execv('/usr/bin/python3',['python3','-I','-B',str(SRC/'pty_bridge.py'), shlex.join(['/usr/bin/python3','-I','-B','-c',program])])
        os.close(slave);os.close(ew);os.close(ar)
        if review:os.close(kr);os.close(ww)
        def read_until(fd,mark):
            buf=b'';end=time.monotonic()+4
            while mark not in buf:
                if not select.select([fd],[],[],max(0,end-time.monotonic()))[0]: self.fail('PTY timeout: '+repr(buf))
                part=os.read(fd,1024);self.assertTrue(part);buf+=part
            return buf
        try:
            output=read_until(master,b'READY');os.write(master,b'https://typed.example ')
            if review:
                self.assertNotIn(b'SIGNED_CHANNEL_TEST',output);self.assertEqual(read_until(wr,b'\n'),b'SIGNED_CHANNEL_TEST\n')
            self.assertFalse(select.select([er],[],[],0.1)[0]);os.write(master,START+b'https://github.com/x/y'+END)
            self.assertEqual(json.loads(read_until(er,b'\n')),[['github.com',443]])
            os.write(aw,b'+');os.write(master,b'FINISH');read_until(master,b'DONE')
        finally:
            os.close(master);os.close(er);os.close(aw);os.waitpid(pid,0)
            if review:os.close(wr)

if __name__=='__main__': unittest.main()
