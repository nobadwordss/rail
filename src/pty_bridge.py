"""Trusted terminal relay. fd 3: physical image gestures; fd 4: parent ACK.
Neither descriptor nor the outer terminal is inherited by the sandbox.
"""
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import sys
import termios
import tty

# -I ignores the script directory; import only our host-controlled sibling.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from display import Display

START, END = b'\x1b[200~', b'\x1b[201~'

class Paste:
    """Count physical Ctrl+V outside bracketed paste. Never retain or interpret pasted text."""
    def __init__(self):
        self.tail = b''
        self.pasting = False

    def feed(self, chunk):
        data, count = self.tail + chunk, 0
        while True:
            marker = END if self.pasting else START
            pos = data.find(marker)
            if pos < 0:
                n = next((i for i in range(len(marker)-1, 0, -1) if data.endswith(marker[:i])), 0)
                self.tail = data[len(data)-n:]
                return count if self.pasting else count + data[:len(data)-n].count(b'\x16')
            if not self.pasting:
                count += data[:pos].count(b'\x16')
            self.pasting = not self.pasting
            data = data[pos+len(marker):]


def writeall(fd, data):
    while data:
        data = data[os.write(fd, data):]


def main():
    if not os.isatty(0) or not os.isatty(1):
        raise SystemExit('An interactive terminal is required')
    basic = sys.argv[2:] == ['--basic']
    original = termios.tcgetattr(0)
    pid, master = pty.fork()
    if pid == 0:
        if not basic and os.environ.get('FH_SESSION_CHANNEL') == '1':
            os.dup2(5, 0); os.dup2(6, 2)
        os.closerange(3, os.sysconf('SC_OPEN_MAX'))
        os.execl(os.environ.get('FH_SH', '/bin/sh'), 'sh', '-c', sys.argv[1])
    if not basic and os.environ.get('FH_SESSION_CHANNEL') == '1':
        os.close(5); os.close(6)
    def resize(*_):
        size = fcntl.ioctl(0, termios.TIOCGWINSZ, bytes(8))
        fcntl.ioctl(master, termios.TIOCSWINSZ, size)
    def stop(*_):
        raise SystemExit(1)
    signal.signal(signal.SIGWINCH, resize)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    detector, display = Paste(), Display()
    try:
        resize()
        tty.setraw(0)
        while True:
            ready, _, _ = select.select([0, master] if basic else [0, master, 4], [], [])
            if 4 in ready:  # unsolicited ACK or parent disappeared: never continue ungoverned
                break
            if 0 in ready:
                data = os.read(0, 8192)
                if not data:
                    break
                keys = detector.feed(data) if not basic and os.environ.get('FH_IMAGE_INPUT') == '1' else 0
                if keys:
                    writeall(3, json.dumps({'imageKeys': min(4, keys)}).encode() + b'\n')
                    if os.read(4, 1) != b'+':
                        break
                writeall(master, data)
            if master in ready:
                try:
                    data = os.read(master, 65536)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not data:
                    break
                writeall(1, display.feed(data))  # never feed terminal output to Paste
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, original)
        os.close(master)
        try:
            os.killpg(pid, signal.SIGHUP)
        except ProcessLookupError:
            pass
        _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status)


if __name__ == '__main__':
    sys.exit(main())
