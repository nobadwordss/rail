"""Isolate only the pinned FreeHand snapshots module's Git, not subprocess globally."""
import os
import subprocess
import stat
import re
from pathlib import Path


class SnapshotProcesses:
    def __getattr__(self, name):
        return getattr(subprocess, name)

    def run(self, argv, **opts):
        if argv[0] != 'git':
            raise RuntimeError('unrecognized snapshot subprocess')
        env = dict(opts['env'], GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0')
        # SRT may expose its protected, previously absent metadata entries as device
        # mounts. Ignore only those precise untracked root names, never real files.
        args = list(argv[1:]); cwd = Path(opts['cwd'])
        if args[-2:] == ['add','-A']:
            omitted = []
            for p in cwd.iterdir():
                if p.name.startswith('.') and re.fullmatch(r'\.[A-Za-z0-9_.-]+',p.name):
                    s = p.lstat()
                    if stat.S_ISCHR(s.st_mode) and s.st_rdev == os.stat('/dev/null').st_rdev:
                        omitted.append(':(top,exclude,literal)'+p.name)
            if omitted: args += ['--','.',*omitted]
        opts['env'] = env
        return subprocess.run([os.environ.get('FH_GIT', 'git'),'-c','core.hooksPath=/dev/null',*args], **opts)


def install():
    from freehand import snapshots
    snapshots.subprocess = SnapshotProcesses()
