#!/usr/bin/python3
"""Real Pi 1.8.0 PTY qualification; fixed inputs, no operator profile or hosted model."""
import ctypes
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pexpect

HERE = Path(__file__).resolve().parent

STAGES = ('initial', 'reload', 'continue', 'explicit', 'resume')
FLAGS = ['--offline', '--no-extensions', '--no-builtin-tools', '--tools', 'rail_bash',
         '--no-mcp', '--no-skills', '--no-themes', '--no-prompt-templates',
         '--no-context-files', '--no-approve']


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.pi = os.environ.get('PI_TEST_BIN') or shutil.which('pi')
        self.assertTrue(self.pi and Path(self.pi).is_absolute(), 'need absolute Pi executable')
        # Core admits only ordinary non-hidden projects below the account home.
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.home(), prefix='rail-pi-life-')))
        self.cwd, agent, home, tmp = [root/n for n in ('project', 'profile', 'home', 'tmp')]
        for d in (self.cwd, agent, home, tmp):
            d.mkdir(mode=0o700)
        self.env = {'HOME': str(home), 'PI_CODING_AGENT_DIR': str(agent), 'TMPDIR': str(tmp),
                    'PATH': '/usr/bin:/bin', 'PI_OFFLINE': '1', 'DO_NOT_TRACK': '1',
                    'TERM': 'xterm-256color', 'LANG': 'C.UTF-8'}
        run = lambda args: subprocess.check_output(args, env=self.env, cwd=self.cwd, text=True, timeout=15)
        self.assertEqual(run([self.pi, '--version']).strip(), '1.8.0')
        run(['/usr/bin/git', 'init', '--quiet', '--template=', '.'])
        (self.cwd/'.git/hooks').mkdir(exist_ok=True)
        self.auth = agent/'auth.json'
        self.auth.write_text('{}')
        self.ext = HERE.parent/'normal.mjs'
        self.assertTrue(self.ext.is_file(), 'qualify the actual trusted entry, not a substitute')
        print('Extension:', self.ext, flush=True)
        self.session_dir = agent/'sessions'
        (self.cwd/'.pi').mkdir()
        # Data, not executable payloads: conflicting defaults and a distinctive context marker.
        (self.cwd/'.pi/settings.json').write_text(json.dumps({'defaultTools': ['read', 'bash']}))
        (self.cwd/'AGENTS.md').write_text('LIFECYCLE_CONTEXT_MUST_BE_ABSENT')
        (agent/'settings.json').write_text(json.dumps({'defaultProvider':'rail-fixture','defaultModel':'local-fixture',
            'defaultTools':['read','edit','bash','write'], 'retry':{'enabled':False}}))
        self.requests, self.errors = [], []
        self.stage = ''
        case = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args): pass
            def do_POST(self):
                try:
                    req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    case.assertEqual(self.path, '/v1/chat/completions')
                    case.assertEqual(req['model'], 'local-fixture')
                    case.assertEqual([t['function']['name'] for t in req['tools']], ['rail_bash'])
                    msgs = req['messages']
                    case.assertNotIn('LIFECYCLE_CONTEXT_MUST_BE_ABSENT', str(msgs))
                    stage = case.stage
                    case.assertIn(stage, STAGES)
                    for prev in STAGES[:STAGES.index(stage)]:
                        case.assertIn('LIFEDONE_'+prev, str(msgs))
                    case.requests.append(stage)
                    done = msgs[-1]['role'] == 'tool'
                    if done:
                        case.assertIn('exit 0', str(msgs[-1]))
                        case.assertIn('proof_'+stage, str(msgs[-1]))
                        delta = {'role':'assistant', 'content':'LIFEDONE_'+stage}
                    else:
                        case.assertEqual(msgs[-1]['role'], 'user')
                        case.assertIn('LIFETURN_'+stage, str(msgs[-1]['content']))
                        # Fixed command: prove host fixture is hidden inside Core and write stage-specific stdin.
                        command = ('test ! -r '+shlex.quote(str(case.auth))+' && cat > result_'+stage+' && printf proof_'+stage)
                        delta = {'role':'assistant', 'tool_calls':[{'index':0,'id':'call_'+stage, 'type':'function',
                                'function':{'name':'rail_bash','arguments':json.dumps({'command':command, 'stdin':'input_'+stage})}}]}
                    def chunk(d,finish=None):
                        return 'data: '+json.dumps({'id':'fixture','object':'chat.completion.chunk','created':1,
                            'model':'local-fixture','choices':[{'index':0,'delta':d,'finish_reason':finish}]})+'\n\n'
                    data=(chunk(delta)+chunk({},'stop' if done else 'tool_calls')+'data: [DONE]\n\n').encode()
                except Exception as e:
                    case.errors.append(repr(e)); self.send_error(400); return
                self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
        server=ThreadingHTTPServer(('127.0.0.1',0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start(); self.addCleanup(server.shutdown)
        (agent/'models.json').write_text(json.dumps({'providers':{'rail-fixture':{
            'baseUrl':f'http://127.0.0.1:{server.server_port}/v1', 'api':'openai-completions',
            'apiKey':'fixture-only', 'models':[{'id':'local-fixture'}]}}}))

    def launch(self, *extra):
        args=[*FLAGS, '-e', str(self.ext), *extra]
        self.tty=pexpect.spawn(self.pi,args,cwd=str(self.cwd),env=self.env,encoding='utf-8',codec_errors='replace',
                               dimensions=(40,160),timeout=18)
        self.addCleanup(self.tty.close, force=True)
        if '--resume' in extra:
            self.tty.expect_exact('Resume Session'); self.tty.expect_exact('LIFETURN_initial'); self.tty.send('\r')
        self.tty.expect_exact('local-fixture')

    def submit(self, text):
        self.tty.send(text); self.tty.send('\r')

    def dispatch(self, stage):
        self.stage = stage
        self.submit('LIFETURN_'+stage)
        try: self.tty.expect_exact('LIFEDONE_'+stage)
        except pexpect.TIMEOUT:
            self.fail(f'{stage}: fixture errors={self.errors}; requests={self.requests}; UI={self.tty.before[-1400:]!r}')
        self.assertEqual((self.cwd/('result_'+stage)).read_text(), 'input_'+stage)
        self.assertEqual(self.requests.count(stage), 2)
        self.assertEqual(self.errors, [])
        self.assertEqual(self.auth.read_bytes(), b'{}')
        print(stage+': rail_bash only, persisted history, sandbox receipt', flush=True)

    def denied(self, stage):
        n=len(self.requests)
        self.submit('!touch denied_'+stage)
        self.tty.expect_exact('refuses')
        self.assertFalse((self.cwd/('denied_'+stage)).exists()); self.assertEqual(len(self.requests),n)

    def quit(self):
        self.submit('/quit'); self.tty.expect(pexpect.EOF); self.tty.close()
        self.assertEqual(self.tty.exitstatus,0)

    def test_native_tui(self):
        self.launch(); self.dispatch('initial'); self.denied('initial')
        # A passive file-open watch, not executable instrumentation. Introduce a harmless
        # project artifact AFTER startup, before /reload and all three reopen routes.
        extdir=self.cwd/'.pi/extensions'; extdir.mkdir()
        artifact=extdir/'inert.js'; artifact.write_text('export default function noop() {}\n')
        libc=ctypes.CDLL(None,use_errno=True)
        watch=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
        self.assertGreaterEqual(watch,0); self.addCleanup(os.close,watch)
        self.assertGreaterEqual(libc.inotify_add_watch(watch,os.fsencode(artifact),0x20),0)  # IN_OPEN
        self.submit('/reload'); self.tty.expect_exact('rail pi --continue'); self.tty.expect(pexpect.EOF); self.tty.close()
        self.assertEqual(self.tty.exitstatus,75); self.launch('--continue')
        self.dispatch('reload'); self.denied('reload'); self.quit()
        sessions=list(self.session_dir.rglob('*.jsonl')); self.assertEqual(len(sessions),1)
        self.launch('--continue'); self.dispatch('continue'); self.denied('continue'); self.quit()
        self.launch('--session', str(sessions[0])); self.dispatch('explicit'); self.denied('explicit'); self.quit()
        self.launch('--resume'); self.dispatch('resume'); self.denied('resume'); self.quit()
        self.assertEqual(list(self.session_dir.rglob('*.jsonl')),sessions)
        msgs=sessions[0].read_text()
        for stage in STAGES: self.assertIn('LIFEDONE_'+stage, msgs)
        messages=[json.loads(row).get('message',{}) for row in msgs.splitlines()]
        refusals=[m for m in messages if m.get('role')=='bashExecution']
        self.assertEqual([m['command'] for m in refusals], ['touch denied_'+s for s in STAGES])
        for m in refusals:
            self.assertEqual(m['exitCode'],1); self.assertIn('refuses',m['output'])
        for stage in STAGES: self.assertFalse((self.cwd/('denied_'+stage)).exists())
        with self.assertRaises(BlockingIOError, msg='project extension was opened or watch invalidated'):
            os.read(watch,4096)


if __name__=='__main__': unittest.main(verbosity=2)
