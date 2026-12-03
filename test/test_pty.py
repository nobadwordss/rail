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
    def test_ctrl_v_vs_paste(self):
        stream = b'X\x16' + START + b'paste \x16' + END + b'\x16\x16' + START + b'overflow' * LIMIT + b'\x16' + END
        for chunks in ([stream], [stream[:4],stream[4:10],stream[10:19],stream[19:]],
                       [bytes([v]) for v in stream[:38]] + [stream[38:]]):
            keys=[];detector=Paste()
            for chunk in chunks: detector.feed(chunk,keys)
            self.assertEqual(sum(keys),3)
    def test_display(self):
        d=Display(); inp='한'.encode()+b'\x1b]52;c;payload\x07\x1b[21t\x1bPstring\x1b\\\x1b[31mred\x1b[?2004h'
        self.assertEqual(b''.join(d.feed(bytes([v])) for v in inp),'한'.encode()+b'\x1b[31mred\x1b[?2004h')
    def test_real_relay(self):
        self.relay(False)
    def test_review_stdio_through_pty(self):
        self.relay(True)
    def test_image_key_real_relay(self):
        self.relay(True, images=True)
    def test_basic_mode_filters_display_without_grant_channels(self):
        self.relay(False, basic=True)
    def relay(self, review, images=False, basic=False):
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
            os.environ.pop('FH_SESSION_CHANNEL', None)
            if images:os.environ['FH_IMAGE_INPUT']='1'
            else:os.environ.pop('FH_IMAGE_INPUT',None)
            if review:
                os.environ['FH_SESSION_CHANNEL']='1';os.dup2(kr,5);os.dup2(ww,6)
            os.closerange(3 if basic else 7 if review else 5,os.sysconf('SC_OPEN_MAX'))
            os.execv('/usr/bin/python3',['python3','-I','-B',str(SRC/'pty_bridge.py'), shlex.join(['/usr/bin/python3','-I','-B','-c',program]), *(['--basic'] if basic else [])])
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
            if basic:
                self.assertEqual(os.read(er,1),b'')  # no event pipe; no ACK or review key
                os.write(master,START+b'https://github.com/x/y'+END+b'\x16FINISH');read_until(master,b'DONE');return
            self.assertFalse(select.select([er],[],[],0.1)[0]);os.write(master,START+b'https://github.com/x/y'+END)
            self.assertEqual(json.loads(read_until(er,b'\n')),[['github.com',443]])
            os.write(aw,b'+')
            if images:
                os.write(master,START+b'hello\x16'+END);self.assertFalse(select.select([er],[],[],0.1)[0]);os.write(master,b'\x16');self.assertEqual(json.loads(read_until(er,b'\n')),{'imageKeys':1});os.write(aw,b'+')
            os.write(master,b'FINISH');read_until(master,b'DONE')
        finally:
            os.close(master);os.close(er);os.close(aw);os.waitpid(pid,0)
            if review:os.close(wr)

if __name__=='__main__': unittest.main()
