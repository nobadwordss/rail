"""End-to-end check of the installed-by-the-test public command, without a real provider."""
import importlib.util
import json

from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('rail_fixture',ROOT/'adapters/pi/test/probe_pi.py')
assert spec and spec.loader
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)

class Public(unittest.TestCase):
    def test_public_normal_and_closed_freehand(self):
        case=fixture.Probe('test_stock_model_turn');self.addCleanup(case.doCleanups);case.setUp()
        stage=case.root/'home'; install=subprocess.run([sys.executable,'-IB',str(ROOT/'normal/install.py')],env={**case.env,'HOME':str(stage)},cwd=stage,capture_output=True,text=True); self.assertEqual(install.returncode,0,install.stderr)
        rail=stage/'.local/bin/rail'; env={**case.env,'HOME':str(Path.home())}; (case.cwd/'.git/hooks').mkdir(exist_ok=True)
        case.program="printf '%s' public-normal > receipt"
        untrusted=case.cwd/'project-sessions'; (case.cwd/'.pi/settings.json').write_text(json.dumps({'sessionDir':str(untrusted)}))
        res=subprocess.run([rail,'pi','-p','run the fixed smoke test'],cwd=case.cwd,env=env,capture_output=True,text=True,timeout=45)
        self.assertEqual(res.returncode,0,res.stderr);self.assertEqual((case.cwd/'receipt').read_text(),'public-normal');self.assertEqual(len(case.requests),2)
        for _,payload in case.requests: self.assertEqual([t['function']['name'] for t in payload['tools']],['rail_bash'])
        self.assertFalse(untrusted.exists()); self.assertEqual(len(list((case.agent/'sessions').rglob('*.jsonl'))),1)
        for cmd,cwd,code in [(['freehand'],case.cwd,78),(['pi','--tools','bash'],case.cwd,1),(['pi'],ROOT,1)]:
            res=subprocess.run([rail,*cmd],cwd=cwd,env=env,capture_output=True,text=True,timeout=8);self.assertEqual(res.returncode,code,res.stderr)
        self.assertEqual(len(case.requests),2)

if __name__=='__main__':unittest.main(verbosity=2)
