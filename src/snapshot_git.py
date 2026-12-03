"""Isolate only the pinned FreeHand snapshots module's Git, not subprocess globally."""
import os
import subprocess
import stat
import re
from pathlib import Path


def mount_points(lines):
    """Field 5 of Linux mountinfo is an absolute byte path with octal escapes."""
    for line in lines:
        fields = line.split(b' ', 5)
        if len(fields) == 6:
            raw = re.sub(rb'\\(040|011|012|134)', lambda m: bytes([int(m[1], 8)]), fields[4])
            yield Path(os.fsdecode(raw))


def masked_names(cwd):
    """Find null-device masks without recursively walking repositories or following links."""
    root = cwd.resolve()
    null_device = os.stat('/dev/null').st_rdev
    # Keep support for original top-level opaque dotfiles, including non-mount device nodes.
    candidates = {p for p in root.iterdir() if p.name.startswith('.')}
    with open('/proc/self/mountinfo', 'rb') as mounts:
        candidates.update(p for p in mount_points(mounts) if p != root and p.is_relative_to(root))
    for entry in sorted(candidates):
        relative = entry.relative_to(root)
        if '.git' in relative.parts:
            continue
        try:
            info = entry.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISCHR(info.st_mode) and info.st_rdev == null_device:
            yield str(relative)


def overlaps_mask(name, masks):
    path = Path(name)
    return any(path.is_relative_to(mask) or mask.is_relative_to(path) for mask in masks)


class SnapshotProcesses:
    def __init__(self, fixes):
        self.fixes = fixes

    def __getattr__(self, name):
        return getattr(subprocess, name)

    def run(self, argv, **opts):
        if argv[0] != 'git':
            raise RuntimeError('unrecognized snapshot subprocess')
        git = [argv[0]]
        if 'git-env' in self.fixes:
            opts['env'] = dict(opts['env'], GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0')
            git = [os.environ.get('FH_GIT', 'git'), '-c', 'core.hooksPath=/dev/null']
        args = list(argv[1:])
        if 'device-masks' in self.fixes and args[-2:] == ['add', '-A']:
            work = Path(opts['cwd'])
            # Git stages embedded checkouts as a single gitlink; check-ignore must
            # not be asked to descend inside them.
            masks = [name for name in masked_names(work) if not any(
                os.path.lexists(work / parent / '.git')
                for parent in Path(name).parents if parent != Path('.'))]
            if masks:
                # Use the snapshot repository's index and ignore rules. Git treats
                # even a negative pathspec naming an already-ignored file as an error.
                result = subprocess.run(
                    [*git, *args[:-2], 'check-ignore', '--stdin', '-z'],
                    input='\0'.join('./' + name for name in masks) + '\0', **opts)
                if result.returncode not in (0, 1):
                    return result
                ignored = {name.removeprefix('./') for name in result.stdout.split('\0')}
                exclusions = [':(top,exclude,literal)' + name for name in masks if name not in ignored]
                if exclusions:
                    args.extend(['--', '.', *exclusions])
        return subprocess.run([*git, *args], **opts)


def install(fixes):
    fixes = frozenset(fixes)
    if not fixes:
        return  # native release: do not even import the private snapshot module
    if fixes - {'git-env', 'device-masks', 'nested-repos'}:
        raise ValueError('Unknown snapshot adapter')
    from freehand import snapshots
    previous = getattr(snapshots, '_srt_fixes', None)
    if previous is not None:
        if previous != fixes:
            raise RuntimeError('Snapshot profile changed in a running session')
        return
    snapshots._srt_fixes = fixes
    if fixes & {'git-env', 'device-masks'}:
        snapshots.subprocess = SnapshotProcesses(fixes)
    if not fixes & {'device-masks', 'nested-repos'}:
        return
    original_restore = snapshots.Snapshots._restore

    def restore(self, commit, changes=None):
        # FreeHand removes changed directories recursively when restoring. A Git
        # link contains only a commit ID, not the nested checkout or its history.
        if changes is None:
            changes = self.changes_since(commit)
        masks = tuple(Path(name) for name in masked_names(self.workdir)) if 'device-masks' in fixes else ()
        for _, name in changes:
            if overlaps_mask(name, masks):
                raise snapshots.SnapshotError(f'Restore would touch a sandbox mask at {name}. Nothing restored.')
            if 'nested-repos' not in fixes:
                continue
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
