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
from snapshot_git import install

class Undo(unittest.TestCase):
    def test_masked_global_config(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp).resolve(); os.environ.update(HOME=str(root),FREEHAND_HOME=str(root/'state'))
            # An invalid real config breaks even `git init` if accidentally consumed.
            (root/'.gitconfig').write_text('[[[invalid global config\n'); session=root/'session';session.mkdir()
            work=root/'repo';work.mkdir(); (work/'note').write_text('before')
            install();snap=Snapshots(session,work);before=snap.checkpoint('first'); self.assertTrue(before,snap.disabled)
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
                install()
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

if __name__=='__main__':unittest.main()
