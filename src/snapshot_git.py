"""Isolate only the pinned FreeHand snapshots module's Git, not subprocess globally."""
import os
import subprocess
import stat
import re
from pathlib import Path


def masked_names(cwd):
    null_device = os.stat('/dev/null').st_rdev
    for entry in cwd.iterdir():
        if re.fullmatch(r'\.[A-Za-z0-9_.-]+', entry.name):
            info = entry.lstat()
            if stat.S_ISCHR(info.st_mode) and info.st_rdev == null_device:
                yield entry.name


class SnapshotProcesses:
    def __getattr__(self, name):
        return getattr(subprocess, name)

    def run(self, argv, **opts):
        if argv[0] != 'git':
            raise RuntimeError('unrecognized snapshot subprocess')
        env = dict(opts['env'], GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0')
        git = [os.environ.get('FH_GIT', 'git'), '-c', 'core.hooksPath=/dev/null']
        args = list(argv[1:])
        opts['env'] = env
        if args[-2:] == ['add', '-A']:
            masks = list(masked_names(Path(opts['cwd'])))
            if masks:
                # Use the snapshot repository's index and ignore rules. Git treats
                # even a negative pathspec naming an already-ignored file as an error.
                result = subprocess.run(
                    [*git, *args[:-2], 'check-ignore', '--stdin', '-z'],
                    input='\0'.join(masks) + '\0', **opts)
                if result.returncode not in (0, 1):
                    return result
                ignored = set(result.stdout.split('\0'))
                exclusions = [':(top,exclude,literal)' + name for name in masks if name not in ignored]
                if exclusions:
                    args.extend(['--', '.', *exclusions])
        return subprocess.run([*git, *args], **opts)


def install():
    from freehand import snapshots
    if isinstance(snapshots.subprocess, SnapshotProcesses):
        return
    snapshots.subprocess = SnapshotProcesses()
    original_restore = snapshots.Snapshots._restore

    def restore(self, commit, changes=None):
        # FreeHand removes changed directories recursively when restoring. A Git
        # link contains only a commit ID, not the nested checkout or its history.
        if changes is None:
            changes = self.changes_since(commit)
        for _, name in changes:
            target = self.workdir / name
            for parent in (target, *target.parents):
                if parent == self.workdir:
                    break
                if os.path.lexists(parent / '.git'):
                    raise snapshots.SnapshotError(f'Use the nested repository to restore {name}.')
            if target.is_dir() and not target.is_symlink():
                def raise_error(error):
                    raise snapshots.SnapshotError(str(error))
                for _, directories, files in os.walk(target, onerror=raise_error):
                    if '.git' in directories or '.git' in files:
                        raise snapshots.SnapshotError(f'Restore would remove a nested repository in {name}.')
        return original_restore(self, commit, changes)

    snapshots.Snapshots._restore = restore
