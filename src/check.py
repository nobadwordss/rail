"""Runs INSIDE the final wrapped command, immediately before FreeHand. No secret reads/logs."""
import errno
import json
import os
import socket
import stat
import sys


def check(paths):
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    except OSError as exc:
        if exc.errno not in {errno.EPERM, errno.EACCES, errno.EAFNOSUPPORT}:
            raise
    else:
        sock.close()
        raise RuntimeError('AF_UNIX is usable; cannot exclude GNOME Keyring/Secret Service access')
    for p, kind in paths:
        try:
            st = os.stat(p)
            if kind == 'dir':
                if stat.S_ISDIR(st.st_mode) and not os.listdir(p):
                    continue
            elif stat.S_ISREG(st.st_mode) and st.st_size == 0:
                continue
            elif stat.S_ISCHR(st.st_mode) and st.st_rdev == os.stat('/dev/null').st_rdev:
                continue
            # A mode-000 file may remain visible; verify open is denied, never read it.
            fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
            os.close(fd)
        except (PermissionError, FileNotFoundError, NotADirectoryError):
            continue
        raise RuntimeError('credential store visible: ' + p)
    for name in ('SSH_AUTH_SOCK', 'GH_TOKEN', 'GITHUB_TOKEN','GIT_ASKPASS','DBUS_SESSION_BUS_ADDRESS'):
        if os.environ.get(name):
            raise RuntimeError('credential channel inherited: ' + name)


if __name__ == '__main__':
    paths, mode, executable, *args = sys.argv[1:]
    check(json.loads(paths))
    if mode == 'stock-doctor':
        print('PASS: configured credential stores masked; AF_UNIX unavailable; no inherited Git/desktop credential channel.',flush=True)
    elif mode == 'doctor':
        # check() already proved AF_UNIX socket creation is denied. This also
        # covers the session bus on headless systems with no D-Bus client.
        print('PASS: configured credential stores masked; AF_UNIX unavailable; no inherited Git/desktop credential channel.',flush=True)
        from pathlib import Path
        os.execv(executable,[executable,'-I','-B',str(Path(__file__).with_name('undo_doctor.py'))])
    elif mode == 'pi':
        from pathlib import Path
        os.execve(executable, [executable, *args],
                  dict(os.environ, LD_PRELOAD=str(Path(__file__).with_name('pi-guard.so'))))
    else:
        os.execv(executable, [executable, *args])
