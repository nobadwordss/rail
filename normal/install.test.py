"""Exercise the user-local install without touching the actual user's rail command."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

INSTALLER=Path(__file__).resolve().with_name('install.py')
class Install(unittest.TestCase):
    def test_switch_owned_link_reinstall_and_preserve_unrelated_files(self):
        with tempfile.TemporaryDirectory() as t:
            home=Path(t).resolve(); cli=home/'.local/bin/rail'; cli.parent.mkdir(parents=True)
            previous=home/'.local/lib/freehand-srt/current/launch.mjs'
            previous.parent.mkdir(parents=True); previous.write_text('// known legacy runner\n')
            cli.symlink_to(previous)
            def install():
                return subprocess.run([sys.executable,'-I',str(INSTALLER)],cwd=home,env={**os.environ,'HOME':str(home)},capture_output=True,text=True)
            first=install(); self.assertEqual(first.returncode,0,first.stderr)
            target=cli.resolve(); self.assertNotEqual(target,previous); self.assertTrue(previous.is_file())
            self.assertTrue((target.parent/'adapters/pi/normal.mjs').is_file());self.assertTrue((target.parent/'core/exec.mjs').is_file())
            refusal=subprocess.run([cli,'freehand'],capture_output=True,text=True); self.assertNotEqual(refusal.returncode,0); self.assertIn('native',refusal.stderr)
            self.assertIn('Normal Mode',subprocess.check_output([cli,'--help'],text=True)); self.assertEqual(install().returncode,0); self.assertEqual(target,cli.resolve())
            cli.unlink(); cli.write_text('unmanaged'); self.assertNotEqual(install().returncode,0); self.assertEqual(cli.read_text(),'unmanaged')

if __name__=='__main__': unittest.main()
