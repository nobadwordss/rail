"""Test upstream *before* importing any adapter. All changes are in disposable worktrees.
--mount-device is for Linux CI: bind /dev/null to a scratch file, never mount on the user's project.
"""
import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import shlex
import tempfile
from unittest.mock import patch


def commit(repo, *args):
    subprocess.run(['git','-C',repo,'-c','user.name=Probe','-c','user.email=probe@invalid',*args],
                   check=True, capture_output=True, timeout=10)


def git_env(snap, work, home):
    (home/'.gitconfig').write_text('[[invalid config\n')
    ref = snap.checkpoint('isolated config')
    if not ref:
        if 'config' not in str(snap.disabled).lower():
            raise RuntimeError(f'unexpected snapshot failure: {snap.disabled}')
        return False
    hooks = snap.git_dir/'hooks'; hooks.mkdir(exist_ok=True)
    hook = hooks/'post-commit'; hook.write_text('#!/bin/sh\ntouch '+shlex.quote(str(work/'hook-ran'))+'\n'); hook.chmod(0o700)
    assert snap.checkpoint('isolated hooks'), snap.disabled
    return not (work/'hook-ran').exists()


def nested(snap, work, home):
    from freehand.snapshots import SnapshotError
    repo = work/'child'; repo.mkdir(); commit(repo,'init','-q'); commit(repo,'commit','--allow-empty','-qm','one')
    ref = snap.checkpoint('before'); assert ref, snap.disabled
    commit(repo,'commit','--allow-empty','-qm','two'); (repo/'uncommitted').write_text('keep')
    try:
        snap.restore(ref)
    except SnapshotError:
        pass
    return (repo/'.git/HEAD').is_file() and (repo/'uncommitted').is_file()


def device(snap, work, home):
    from freehand.snapshots import SnapshotError
    folder = work/'.claude'; folder.mkdir(); mask = folder/'agents'; mask.touch()
    sibling = folder/'note'; sibling.write_text('before'); marker = work/'other'; marker.write_text('keep')
    subprocess.run(['sudo','-n','mount','--bind','/dev/null',mask],check=True)
    try:
        assert mask.is_char_device() and mask.stat().st_rdev == Path('/dev/null').stat().st_rdev
        ref = snap.checkpoint('real nested mask')
        if not ref:
            if '.claude/agents' not in str(snap.disabled):
                raise RuntimeError(f'unexpected snapshot failure: {snap.disabled}')
            return False
        sibling.write_text('after'); snap.restore(ref)
        if sibling.read_text() != 'before': return False
        # Supply a restore that would touch a mask's ancestor. Refusal must precede mutation.
        try:
            snap._restore(ref,[('A','other'),('A','.claude')])
        except (SnapshotError,OSError):
            pass
        return marker.is_file() and sibling.is_file() and mask.is_char_device()
    finally:
        subprocess.run(['sudo','-n','umount',mask],check=True)


def exercise(probe):
    from freehand.snapshots import Snapshots
    with tempfile.TemporaryDirectory() as d:
        home=Path(d).resolve(); work=home/'work'; work.mkdir(); sess=home/'session'; sess.mkdir()
        with patch.dict(os.environ,HOME=d,FREEHAND_HOME=str(home/'state'),GIT_CONFIG_GLOBAL='/dev/null',GIT_CONFIG_NOSYSTEM='1',LC_ALL='C'):
            return probe(Snapshots(sess,work),work,home)


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--mount-device',action='store_true'); parser.add_argument('--adapted',action='store_true'); args=parser.parse_args()
    src=Path(__file__).resolve().parents[1]/'src'; ver=version('freehand-ai')
    profile=json.loads((src/'freehand-compat.json').read_text()).get(ver)
    if args.adapted:
        if not profile: raise SystemExit('No reviewed adapters for this release')
        import sys
        sys.path.insert(0,str(src)); from snapshot_git import install
        install(profile['undo'])
    failures=[]
    for name,probe in [('git-env',git_env),('nested-repos',nested),('device-masks',device)]:
        if probe is device and not args.mount_device:
            print('SKIP device-masks: real bind mount required'); continue
        ok=exercise(probe); print(ver, 'adapted' if args.adapted else 'stock', name, 'PASS' if ok else 'NEEDS FIX')
        if profile and ok != (args.adapted or name not in profile['undo']): failures.append(name)
    if failures: raise SystemExit('Unexpected behavior; review adapter list for: '+', '.join(failures))

if __name__=='__main__':main()
