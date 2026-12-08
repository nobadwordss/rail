#!/usr/bin/env python3
"""Inside-sandbox half of test-session.py. Only run it through that script.

FreeHand 0.1.3 accepts completed JSON replies to streaming chat requests. This
fixture drives its real bash tool twice; it never executes the tool commands.
"""

import json
import os
from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import pwd
import secrets
import shlex
import shutil
import subprocess
import sys
import threading

MODEL = 'rail-offline-fixture'
KEY_NAME = 'RAIL_OFFLINE_TEST_DUMMY_KEY'
KEY = 'local-test-only'
FOLLOW_UP = 'Confirm that this is the same conversation.'
RESUMED = 'Confirmed the restored conversation.'
FIXED = 'def greeting(name):\n    return f"Hello, {name}!"\n'
EDIT = 'printf %s ' + shlex.quote(FIXED) + ' > greeting.py'
TEST = '/usr/bin/python3 -B -m unittest -q test_greeting'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def user_prompt(run):
    return f'Fix greeting.py and run its unit test. Conversation marker: {run["user"]}'


def has_history(messages, run, resumed=False):
    # Match in order and in the correct roles, not in tool arguments or the system prompt.
    expected = [('user', user_prompt(run)), ('assistant', run['assistant'])]
    if resumed:
        expected.append(('user', FOLLOW_UP))
    for message in messages:
        role, text = expected[0]
        content = message.get('content')
        if message.get('role') == role and isinstance(content, str) and (
                text in content if text == user_prompt(run) else text == content):
            expected.pop(0)
            if not expected:
                return
    raise ValueError(f'Missing {expected[0][0]} message in saved/restored history')


def bash(call_id, description, command):
    return {'role': 'assistant', 'content': None, 'tool_calls': [{
        'type': 'function', 'id': call_id, 'function': {'name': 'bash', 'arguments': json.dumps({
            'command': command, 'description': description})}}]}


class Conversation:
    def __init__(self, phase, run):
        self.phase, self.run, self.count = phase, run, 0
        self.error = None

    def reply(self, body):
        require(body.get('model') == MODEL, 'Wrong model')
        messages = body['messages']
        last = messages[-1]
        if self.phase == 'resume':
            require(self.count == 0 and last == {'role': 'user', 'content': FOLLOW_UP},
                    'Expected a fresh follow-up request')
            has_history(messages, self.run, resumed=True)
            return {'role': 'assistant', 'content': RESUMED}
        if self.count == 0:
            require(last['role'] == 'user' and user_prompt(self.run) in last['content'], 'Missing initial user marker')
            require(any(t['function']['name'] == 'bash' for t in body['tools']), 'FreeHand did not advertise bash')
            return bash('edit_file', 'Fix the greeting function', EDIT)
        # FreeHand appends harness accounting after a tool reply; select the actual tool event.
        last = next((m for m in reversed(messages) if m.get('role') == 'tool'), {})
        require('[exit 0,' in last.get('content',''), 'Missing successful tool result: ' + repr(last.get('content',''))[:500])
        if self.count == 1:
            require(last['tool_call_id'] == 'edit_file', 'Missing edit tool result')
            return bash('run_test', 'Run the greeting unit test', TEST)
        require(self.count == 2 and last['tool_call_id'] == 'run_test', 'Unexpected tool result')
        require('Ran 1 test in ' in last['content'] and '\nOK\n' in last['content'], 'Unit test did not pass')
        return {'role': 'assistant', 'content': self.run['assistant']}


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, conversation, **kwargs):
        self.conversation = conversation
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):
        pass  # Do not log headers, request bodies, or user data.

    def do_POST(self):
        conv = self.conversation
        try:
            require(self.path == '/v1/chat/completions', 'Unexpected provider endpoint')
            require(self.headers.get('Authorization') == 'Bearer ' + KEY, 'Expected the dummy key only')
            n = int(self.headers['Content-Length'])
            require(0 < n < 4_000_000, 'Invalid request size')
            message = conv.reply(json.loads(self.rfile.read(n)))
            choice = {'message': message, 'index': 0, 'finish_reason': 'tool_calls' if message.get('tool_calls') else 'stop'}
            result = {'object': 'chat.completion', 'model': MODEL, 'choices': [choice]}
            status = 200
            conv.count += 1
        except (KeyError, IndexError, TypeError, ValueError) as error:
            conv.error = str(error)
            result, status = {'error': {'message': conv.error}}, 400
        data = json.dumps(result).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def verify_saved(run, resumed=False):
    d = Path(run['path'])
    require(d.name == run['id'] and d.is_absolute(), 'Invalid session path')
    metadata = json.loads((d / 'session.json').read_text())
    require(metadata['id'] == run['id'] and Path(metadata['cwd']).resolve() == Path.cwd(),
            'Saved session ID or project directory mismatch')
    cfg = json.loads((d / 'config.json').read_text())
    require(cfg['api_base'] == f'http://127.0.0.1:{run["port"]}/v1' and cfg['provider'] == 'openai-chat'
            and cfg['model'] == MODEL and cfg['api_key_env'] == KEY_NAME, 'Unexpected saved provider config')
    items = json.loads((d / 'transcript.json').read_text())['items']
    has_history(items, run, resumed=resumed)
    if resumed:
        require(any(m.get('role') == 'assistant' and m.get('content') == RESUMED for m in items),
                'Resumed reply not saved')


def main(args):
    phase, *prior = args
    require(phase in ('start', 'resume') and len(prior) == int(phase == 'resume'), 'Invalid driver arguments')
    freehand = shutil.which(os.environ.get('RAIL_FREEHAND') or 'freehand')
    if not freehand:
        raise ValueError('FreeHand not visible inside Rail; check its executable and interpreter mount')
    fh_home = Path(os.environ.get('FREEHAND_HOME') or Path.home() / '.freehand').resolve()
    require(fh_home != Path(pwd.getpwuid(os.getuid()).pw_dir) / '.freehand', 'Refusing the normal FreeHand store')
    run: dict = json.loads(prior[0]) if prior else {'user': 'user-' + secrets.token_hex(16),
                                                    'assistant': 'assistant-' + secrets.token_hex(16), 'port': 0}
    if prior:
        verify_saved(run)  # Before launching FreeHand again: do not reconstruct or rewrite its state.
    conv = Conversation(phase, run)
    with HTTPServer(('127.0.0.1', run['port']), partial(Handler, conversation=conv)) as server:
        run['port'] = server.server_port  # Rebind exactly the saved provider port in the new sandbox.
        base = f'http://127.0.0.1:{server.server_port}'

        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            # Retain Rail's home, runtime paths and shell environment. Direct the provider to
            # loopback; any incidental proxied HTTP(S) goes to the fixture, not a live service.
            env = {**os.environ, KEY_NAME: KEY, 'NO_PROXY': '127.0.0.1', 'no_proxy': '127.0.0.1',
                   'http_proxy': base, 'https_proxy': base, 'HTTP_PROXY': base, 'HTTPS_PROXY': base,
                   'PYTHONDONTWRITEBYTECODE': '1'}
            flags = (['--resume', run['id'], '-p', FOLLOW_UP] if prior else
                     ['--provider', 'openai-chat', '--api-base', base + '/v1', '--model', MODEL,
                      '--api-key-env', KEY_NAME, '-p', user_prompt(run)])
            ver = subprocess.run([freehand, '--version'], env=env, capture_output=True, text=True,
                                 stdin=subprocess.DEVNULL, timeout=10, check=True)
            require(ver.stdout.strip() == 'freehand 0.1.3', 'Requires FreeHand 0.1.3, got ' + ver.stdout.strip())
            proc = subprocess.run([freehand, '--json', *flags], env=env, capture_output=True,
                                  text=True, stdin=subprocess.DEVNULL, timeout=60)
        finally:
            server.shutdown()
            worker.join()
    require(conv.error is None, 'Fixture rejected request: ' + str(conv.error))
    require(proc.returncode == 0, f'FreeHand exited {proc.returncode}: {proc.stderr[-1600:]} {proc.stdout[-800:]}')
    require(conv.count == (1 if prior else 3), f'Unexpected provider request count: {conv.count}')
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    session, = (e for e in events if e['type'] == 'session')
    result, = (e for e in events if e['type'] == 'result')
    require(session['resumed'] == bool(prior) and session['version'] == '0.1.3', 'Wrong FreeHand session event')
    if prior:
        require((session['id'], session['path']) == (run['id'], run['path']), 'Resumed a different session')
    else:
        run.update(id=session['id'], path=session['path'])
    require(result['summary'] == (RESUMED if prior else run['assistant']), 'Unexpected final FreeHand reply')
    verify_saved(run, resumed=bool(prior))
    print('RAIL_SESSION_RESULT ' + json.dumps(run))


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f'Fixture failed: {error}')
