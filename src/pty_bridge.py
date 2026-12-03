"""Trusted terminal relay. fd 3: completed physical pastes; fd 4: parent ACK.
Neither descriptor nor the outer terminal is inherited by the sandbox.
"""
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import sys
import termios
import tty
from urllib.parse import urlsplit

# -I ignores the script directory; import only our host-controlled sibling.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from display import Display

START, END = b'\x1b[200~', b'\x1b[201~'
LIMIT = 64 * 1024
LINK = re.compile(r'''(?:^|[\s(<\["'])((?:https?://)[^\s<>"'`]+)''', re.I)


def origins(data):
    result = set()
    for m in LINK.finditer(data.decode('utf8', 'replace')):
        try:
            url = urlsplit(m[1].rstrip('.,;!)]}'))
            if url.username is not None or '\\' in m[1] or not url.hostname:
                continue
            result.add((url.hostname, url.port if url.port is not None else (443 if url.scheme.lower() == 'https' else 80)))
        except ValueError:
            continue
    return sorted(result)[:64]


class Paste:
    def __init__(self):
        self.buf = b''
        self.content = None
        self.overflow = False

    def feed(self, chunk, keys=None):
        self.buf += chunk
        events = []
        while True:
            marker = END if self.content is not None else START
            pos = self.buf.find(marker)
            if pos < 0:
                # Only a suffix which could be the start of the marker is pending.
                n = next((n for n in range(len(marker)-1, 0, -1) if self.buf.endswith(marker[:n])), 0)
                head, self.buf = self.buf[:len(self.buf)-n], self.buf[len(self.buf)-n:]
            else:
                head, self.buf = self.buf[:pos], self.buf[pos+len(marker):]
            if keys is not None and self.content is None and b'\x16' in head:
                keys.append(head.count(b'\x16'))
            if self.content is not None and not self.overflow:
                if len(self.content) + len(head) <= LIMIT:
                    self.content.extend(head)
                else:
                    self.overflow = True
                    self.content.clear()
            if pos < 0:
                break
            if marker == START:
                self.content, self.overflow = bytearray(), False
            else:
                if not self.overflow:
                    events.extend(origins(self.content))
                self.content = None
        return events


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
                keys = [] if os.environ.get('FH_IMAGE_INPUT') == '1' else None
                grants = [] if basic else detector.feed(data, keys)
                if keys:
                    writeall(3, json.dumps({'imageKeys': min(4, sum(keys))}).encode() + b'\n')
                    if os.read(4, 1) != b'+':
                        break
                if grants:
                    writeall(3, json.dumps(grants).encode() + b'\n')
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
