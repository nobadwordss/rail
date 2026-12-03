"""Execute with the installed FreeHand venv, not system Python."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from freehand.snapshots import Snapshots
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
if __name__=='__main__':unittest.main()
