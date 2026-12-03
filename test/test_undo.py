"""Execute with the installed FreeHand venv, not system Python."""
import os
from pathlib import Path
import subprocess
from unittest.mock import patch
import sys
import tempfile
import unittest
from freehand.snapshots import Snapshots, SnapshotError
sys.path.insert(0,str((Path(__file__).resolve().parents[1] / 'src')))
from snapshot_git import install, masked_names, mount_points
FIXES = ['git-env', 'device-masks', 'nested-repos']

class Undo(unittest.TestCase):
    def test_masked_global_config(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp, patch.dict(os.environ):
            root=Path(tmp).resolve(); os.environ.update(HOME=str(root),FREEHAND_HOME=str(root/'state'))
            # An invalid real config breaks even `git init` if accidentally consumed.
            (root/'.gitconfig').write_text('[[[invalid global config\n'); session=root/'session';session.mkdir()
            work=root/'repo';work.mkdir(); (work/'note').write_text('before')
            install(FIXES);snap=Snapshots(session,work);before=snap.checkpoint('first'); self.assertTrue(before,snap.disabled)
            (work/'note').write_text('after');(work/'new').touch();snap.restore(before)
            self.assertEqual((work/'note').read_text(),'before');self.assertFalse((work/'new').exists());self.assertFalse((work/'.git').exists())
    def test_ignored_and_unignored_masks_with_embedded_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / 'work'
            session = root / 'session'
            nested = work / 'srt-auto'
            nested.mkdir(parents=True)
            session.mkdir()
            (work / '.gitignore').write_text('.bashrc\n')
            for name in ('.bashrc', '.profile', 'note'):
                (work / name).write_text('before')
            git = ['git', '-C', str(nested), '-c', 'user.name=test', '-c', 'user.email=test@example.org']
            with patch.dict(os.environ, HOME=tmp, FREEHAND_HOME=str(root / 'state'), GIT_CONFIG_GLOBAL='/dev/null'):
                subprocess.run(git + ['init', '-q'], check=True)
                subprocess.run(git + ['commit', '-qm', 'nested', '--allow-empty'], check=True)
                install(FIXES)
                with patch('snapshot_git.masked_names', return_value=['.bashrc', '.profile']):
                    snap = Snapshots(session, work)
                    ref = snap.checkpoint('before')
                    self.assertTrue(ref, snap.disabled)
                    (work / 'note').write_text('after')
                    self.assertEqual(snap.restore(ref), [('M', 'note')])
                    self.assertEqual((work / 'note').read_text(), 'before')
                    names = snap._git('ls-files').splitlines()
                    self.assertNotIn('.profile', names)
                    self.assertNotIn('.bashrc', names)
                    subprocess.run(git + ['commit', '-qm', 'second', '--allow-empty'], check=True)
                    with self.assertRaisesRegex(SnapshotError, 'nested repository'):
                        snap.restore(ref)
                    self.assertTrue((nested / '.git' / 'HEAD').is_file())

    def test_mount_points_handle_spaces_backslashes_and_non_ascii(self):
        line = b'11 10 0:1 / /work/Korean-\xed\x95\x9c\\040x\\134y\\011z ro - tmpfs tmpfs ro\n'
        self.assertEqual(list(mount_points([line])), [Path('/work/Korean-한 x\\y\tz')])

    def test_device_discovery_at_depth_without_following_symlinks(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            work = Path(tmp).resolve(); folder = work / '.claude'; folder.mkdir()
            devices = {folder / 'agents', work / '.bashrc', work.parent / 'outside'}
            regular = folder / 'commands'; regular.touch()
            link = work / '.link'; link.symlink_to('/dev/null'); (work / '.bashrc').touch()
            real_lstat = Path.lstat
            def lstat(p):
                return os.stat('/dev/null') if p in devices else real_lstat(p)
            with patch('snapshot_git.mount_points', return_value=[*devices, regular, link]), patch.object(Path, 'lstat', lstat):
                self.assertEqual(list(masked_names(work)), ['.bashrc', '.claude/agents'])

    def test_nested_masks_skip_only_devices_and_refuse_restore_before_any_change(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root = Path(tmp).resolve(); work = root / 'work'; sess = root / 'session'
            folder = work / '.claude'; folder.mkdir(parents=True); sess.mkdir()
            (work / '.gitignore').write_text('.claude/ignored\n')
            names = ['.claude/agents', '.claude/ignored', '.claude/[a]*']
            for name in [*names, '.claude/note', 'other']:
                (work / name).write_text('before')
            with patch.dict(os.environ, FREEHAND_HOME=str(root / 'state')), patch('snapshot_git.masked_names', return_value=names):
                install(FIXES); snap = Snapshots(sess, work); ref = snap.checkpoint('before')
                self.assertTrue(ref, snap.disabled)
                tracked = snap._git('ls-files', '-z').split('\0')
                self.assertIn('.claude/note', tracked)
                for name in names:
                    self.assertNotIn(name, tracked)
                (folder / 'note').write_text('after')
                self.assertEqual(snap.restore(ref), [('M', '.claude/note')])
                self.assertEqual((folder / 'note').read_text(), 'before')
                for suspect in ['.claude', '.claude/agents', '.claude/agents/old-file']:
                    with self.assertRaisesRegex(SnapshotError, 'sandbox mask'):
                        snap._restore(ref, [('A', 'other'), ('A', suspect)])
                    self.assertEqual((work / 'other').read_text(), 'before')
                self.assertTrue((folder / 'agents').is_file())

if __name__=='__main__':unittest.main()
