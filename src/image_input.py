"""Private one-way image replies on the retained bootstrap pipe, never on the PTY."""
import hashlib
import hmac
import os
import select
import struct
import time

MAX_IMAGE = 4_000_000
ERRORS = {1: 'No local Wayland clipboard here (SSH/tmux or no desktop). Drop an image file instead.',
          2: 'Install wl-clipboard on the host, or drop an image file.',
          3: 'No readable PNG on the clipboard. Copy an image or drop the file.',
          4: 'Clipboard image exceeds the 4 MB bridge limit. Drop a smaller file.',
          5: 'Press Ctrl+V in the FreeHand input to attach an image.'}


def exact(fd, n, deadline):
    data = bytearray()
    while len(data) < n:
        if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
            raise TimeoutError
        chunk = os.read(fd, min(n-len(data), 65536))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return data


def install(ui, key, wire, incoming):
    seq = 0
    broken = False

    def paste(self):
        nonlocal seq, broken
        if not broken:
            try:
                seq += 1
                mac = hmac.new(key, f'image:{seq}'.encode(), hashlib.sha256).hexdigest()
                os.write(wire, f'FH-IMAGE {seq} {mac}\n'.encode())
                deadline = time.monotonic() + 4
                ack, status, size = struct.unpack('>IBI', exact(incoming, 9, deadline))
                if ack != seq or size > MAX_IMAGE or (status and size):
                    raise ValueError
                if status in ERRORS:
                    self.flash(ERRORS[status]); return None
                if status or not size:
                    raise ValueError
                data = bytes(exact(incoming, size, deadline))
                if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                    raise ValueError
                token = self.add_image(data, 'clipboard')
                return token + ' ' if token else None
            except (OSError, ValueError, EOFError):
                # Do not carry a partial reply into a later gesture.
                broken = True
                os.close(incoming)
        self.flash('Clipboard bridge unavailable. Drop an image file or restart srt freehand.')
        return None
    ui.Interactive.paste_image = paste


def local_selection(ui):
    """SRT blocks desktop writes and OSC 52. Do not run wl-copy on TUI selection
    or /copy and then incorrectly claim success. Native terminal copy still works.
    """
    hint = 'Use terminal selection (Shift+drag), then the terminal Copy shortcut.'
    make_prompt = ui.Interactive.make_prompt

    def prompt(self):
        area = make_prompt(self)
        if self.log is not None:
            self.log.on_copy = lambda _text: self.flash(hint)
        return area

    ui.Interactive.make_prompt = prompt
    ui.Interactive.copy = lambda self, arg='': self.flash(hint)
