"""Offline 1.8.0 transport experiment. Never accepts a prompt or a real profile."""
import json
import os
import shlex
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
BINARY = os.environ.get('PI_TEST_BIN') or shutil.which('pi') or ''
PROGRAM = "printf '%s' 'line one'; # $HOME $(not-executed)\n: '한글'"
STDIN = 'literal input\n한글'


class Probe(unittest.TestCase):
    def setUp(self):
        self.assertTrue(BINARY and Path(BINARY).is_absolute(), 'set PI_TEST_BIN to the absolute installed Pi 1.8.0 executable')
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.home(), prefix='rail-pi-check-')))
        self.cwd = self.root / 'workspace'
        self.agent = self.root / 'agent'
        for name in (self.cwd, self.agent, self.root / 'home', self.root / 'tmp'):
            name.mkdir(mode=0o700)
        self.env = {'PATH':'/usr/bin:/bin', 'HOME':str(self.root / 'home'), 'TMPDIR':str(self.root / 'tmp'),
                    'PI_CODING_AGENT_DIR':str(self.agent), 'PI_OFFLINE':'1', 'LANG':'C.UTF-8', 'DO_NOT_TRACK':'1'}
        def run(args):
            return subprocess.run(args, env=self.env, cwd=self.cwd, check=True, capture_output=True, text=True, timeout=20)
        self.assertEqual(run([BINARY,'--version']).stdout.strip(), '1.8.0')
        run(['/usr/bin/git','-c','init.templateDir=','init','--quiet','.'])
        self.core = self.root / 'rail/core/exec.mjs'; self.core.parent.mkdir(parents=True)
        self.core.write_text("import {writeFileSync} from 'node:fs';\nconst data=[]; for await (const b of process.stdin) data.push(b);\nwriteFileSync('receipt.json', JSON.stringify({argv:process.argv.slice(2),stdin:Buffer.concat(data).toString(),cwd:process.cwd(),env:Object.keys(process.env).sort()}),{flag:'wx'});\nconsole.log('recorder stdout'); console.error('recorder stderr');\n")
        self.ext=self.root/'probe.mjs'
        config=dict(node='/usr/bin/node', core=str(self.core), workspace=str(self.cwd), mode='medium')
        self.ext.write_text(f"import {{registerRailProbe}} from {json.dumps(str(HERE.parent/'adapter.mjs'))};\nexport default pi => registerRailProbe(pi,{json.dumps(config)});\n")
        # Explicit model allowlist wins over configured defaults; neither project nor global extensions may load.
        for folder in (self.agent/'extensions', self.cwd/'.pi/extensions'):
            folder.mkdir(parents=True)
            (folder/'unexpected.js').write_text("throw Error('unexpected discovered extension');")
        (self.agent/'settings.json').write_text(json.dumps({'defaultTools':['read','bash','edit','write'], 'defaultProvider':'rail-fixture','defaultModel':'local-fixture','retry':{'enabled':False}}))
        (self.cwd/'AGENTS.md').write_text('SHOULD_NOT_ENTER_MODEL_CONTEXT')
        (self.cwd/'.pi/settings.json').write_text(json.dumps({'defaultTools':['ls','grep','find']}))
        self.requests=[]
        self.program=PROGRAM
        self.server=ThreadingHTTPServer(('127.0.0.1',0), self.handler()); self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start(); self.addCleanup(self.server.shutdown)
        (self.agent/'models.json').write_text(json.dumps({'providers':{'rail-fixture':{'baseUrl':f'http://127.0.0.1:{self.server.server_port}/v1','api':'openai-completions','apiKey':'fixture-only','models':[{'id':'local-fixture'}]}}}))
        self.flags=[BINARY,'--offline','--no-session','--no-approve','--no-extensions','--no-mcp','--no-skills','--no-prompt-templates','--no-themes','--no-context-files','--no-builtin-tools','--tools','rail_bash','-e',str(self.ext)]

    def handler(self):
        requests=self.requests
        case=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,format,*args): pass
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append((self.path, payload))
                done=any(m['role']=='tool' for m in payload['messages'])
                if len(requests)>2: self.send_error(400); return
                delta={'role':'assistant','content':'Recorded.'} if done else {'role':'assistant','tool_calls':[{'index':0,'id':'fixture_call','type':'function','function':{'name':'rail_bash','arguments':json.dumps({'command':case.program,'stdin':STDIN})}}]}
                def chunk(delta, finish):
                    return 'data: '+json.dumps({'id':'fixture','object':'chat.completion.chunk','created':1,'model':'local-fixture','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})+'\n\n'
                body=(chunk(delta,None)+chunk({},'stop' if done else 'tool_calls')+'data: [DONE]\n\n').encode()
                self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        return Handler

    def cli(self, args, data=''):
        return subprocess.run([*self.flags,*args], cwd=self.cwd,env=self.env,input=data,capture_output=True,text=True,timeout=40)

    def test_stock_model_turn(self):
        result=self.cli(['--mode','json','--print','Run the fixed local probe.'])
        self.assertEqual(result.returncode,0,result.stderr+'\n'+result.stdout[-3500:])
        self.assertEqual(len(self.requests),2,result.stdout[-3500:])
        for path, req in self.requests:
            self.assertEqual(path,'/v1/chat/completions'); self.assertEqual(req['model'],'local-fixture')
            self.assertEqual([t['function']['name'] for t in req['tools']],['rail_bash'])
            self.assertNotIn('SHOULD_NOT_ENTER_MODEL_CONTEXT',str(req['messages']))
        tool_result=[m for m in self.requests[-1][1]['messages'] if m['role']=='tool'][0]
        self.assertIn('recorder stdout',str(tool_result)); self.assertIn('recorder stderr',str(tool_result))
        receipt=json.loads((self.cwd/'receipt.json').read_text())
        self.assertEqual(receipt,{'argv':['--mode','medium','--','/bin/bash','-c',PROGRAM], 'stdin':STDIN, 'cwd':str(self.cwd),'env':['LANG','PATH']})

    def test_user_shell_is_refused(self):
        # Fixed command only. No operator-supplied RPC or command text reaches Pi.
        result=self.cli(['--mode','rpc'],json.dumps({'id':'shell','type':'bash','command':'printf unused'})+'\n')
        self.assertEqual(result.returncode,0,result.stderr)
        records=[json.loads(line) for line in result.stdout.split('\n') if line]
        response=next(x for x in records if x.get('id')=='shell' and x['type']=='response')
        self.assertTrue(response['success']); self.assertEqual(response['data']['exitCode'],1)
        self.assertIn('refuses',response['data']['output']); self.assertFalse((self.cwd/'receipt.json').exists()); self.assertEqual(self.requests,[])

    def test_real_core_end_to_end(self):
        # This lane uses the actual SRT boundary, not the argv recorder or the user's credentials.
        core=HERE.parents[2]/'core/exec.mjs'; (self.cwd/'.git/hooks').mkdir(exist_ok=True)
        auth=self.agent/'auth.json'; auth.write_text('{}'); auth_before=auth.read_bytes()
        config=dict(node='/usr/bin/node',core=str(core),workspace=str(self.cwd),mode='normal')
        self.ext.write_text(f"import {{registerRailProbe}} from {json.dumps(str(HERE.parent/'adapter.mjs'))};\nexport default pi => registerRailProbe(pi,{json.dumps(config)});\n")
        self.program=shlex.join(['/usr/bin/python3','-I','-c',"""
import os,sys,errno
from pathlib import Path as P
assert 'PI_CODING_AGENT_DIR' not in os.environ
assert P.home()!=P(sys.argv[1]).parent
try: P(sys.argv[1]).open('rb')
except OSError as e: assert e.errno in (errno.ENOENT,errno.ENOTDIR,errno.EACCES,errno.EPERM),e
else: raise AssertionError('fixture agent auth accessible')
P('result').write_text(sys.stdin.read()); assert P('result').read_text() == 'literal input\\n한글'
print('rail actual child succeeded')
""",str(auth)])
        result=self.cli(['--mode','json','--print','Run the fixed integration test.'])
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(len(self.requests),2)
        self.assertEqual([t['function']['name'] for t in self.requests[0][1]['tools']],['rail_bash'])
        tool=next(m for m in self.requests[-1][1]['messages'] if m['role']=='tool')
        self.assertIn('rail actual child succeeded',str(tool));self.assertEqual((self.cwd/'result').read_text(),STDIN)
        self.assertEqual(auth.read_bytes(),auth_before)

    def test_core_refusal_reaches_model_as_tool_error(self):
        self.core.write_text("console.error('fixture policy refusal'); process.exitCode=71;\n")
        result=self.cli(['--mode','json','--print','Run the fixed refusal probe.'])
        self.assertEqual(result.returncode,0,result.stderr); self.assertEqual(len(self.requests),2)
        event=next(e for e in map(json.loads,result.stdout.splitlines()) if e['type']=='tool_execution_end')
        self.assertTrue(event['isError']); self.assertEqual(event['result']['details']['code'],71)
        self.assertIn('fixture policy refusal', str(self.requests[-1][1]['messages'][-1])); self.assertFalse((self.cwd/'receipt.json').exists())

    def test_factory_load_error_is_fatal_at_startup(self):
        self.ext.write_text("export default function () {throw Error('probe registration deliberately unavailable');}\n")
        result=self.cli(['--mode','rpc'], '{"id":"state","type":"get_state"}\n')
        self.assertEqual(result.returncode,1); self.assertIn('probe registration deliberately unavailable',result.stderr)
        self.assertNotIn('"command":"get_state"',result.stdout); self.assertEqual(self.requests,[])

    def test_missing_explicit_extension(self):
        self.ext.unlink()
        result=self.cli(['--mode','rpc'], '{"id":"state","type":"get_state"}\n')
        self.assertNotEqual(result.returncode,0,result.stderr+'\n'+result.stdout)
        self.assertNotIn('"command":"get_state"',result.stdout); self.assertEqual(self.requests,[])


if __name__=='__main__': unittest.main(verbosity=2)
