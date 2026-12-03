"""Check the pinned adapter bootstrap and per-fix wiring in fresh interpreter state."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import patch

SRC=Path(__file__).resolve().parents[1]/'src'
sys.path.insert(0,str(SRC))
import snapshot_git
import freehand_compat as compat


class Compatibility(unittest.TestCase):
    def test_profile_and_recheck(self):
        with patch.dict(os.environ, FH_FREEHAND_VERSION='0.1.1'), patch.object(compat,'installed_version',return_value='0.1.2'):
            with self.assertRaises(SystemExit):compat.installed_profile()
        with patch.dict(os.environ, FH_FREEHAND_VERSION='0.1.2'), patch.object(compat,'installed_version',return_value='0.1.2'):
            self.assertEqual(compat.installed_profile(),{})

    def test_independent_fix_installation(self):
        for fixes,intercept_git,intercept_restore in [([],False,False),(['git-env'],True,False),
                (['device-masks'],True,True),(['nested-repos'],False,True)]:
            class Snapshots:
                def _restore(self,commit,changes=None): pass
            original=Snapshots._restore; native=types.SimpleNamespace(subprocess=subprocess,Snapshots=Snapshots)
            with self.subTest(fixes=fixes),patch.dict(sys.modules,freehand=types.SimpleNamespace(snapshots=native)):
                snapshot_git.install(fixes);snapshot_git.install(fixes)
                self.assertEqual(native.subprocess is not subprocess,intercept_git)
                self.assertEqual(native.Snapshots._restore is not original,intercept_restore)

    def test_installed_bootstrap_still_enters_the_original_cli(self):
        if compat.installed_version()!='0.1.1': self.skipTest('test for the reviewed release')
        with TemporaryDirectory() as d:
            env=dict(HOME=d,PATH='/usr/bin:/bin',FH_FREEHAND_VERSION='0.1.1',FH_REVIEW='1',FH_SRT_STATUS=d+'/denials')
            result=subprocess.run([sys.executable,'-I','-B',str(SRC/'single_session.py'),'--help'],input=b'A'*32,
                                  env=env,cwd=d,capture_output=True,timeout=8)
            self.assertEqual(result.returncode,0,result.stderr+result.stdout)
            self.assertIn(b'--resume',result.stdout)

if __name__=='__main__':unittest.main()
