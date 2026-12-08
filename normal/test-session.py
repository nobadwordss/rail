#!/usr/bin/env python3
"""Test a real FreeHand 0.1.3 edit, test and resume through Linux Rail.

Run from any directory: python3 /absolute/path/to/rail/normal/test-session.py
Needs a non-root, proxy-free Linux account, the normal-mode CLI and its
prerequisites, Node, Git, system Python 3, and a FreeHand 0.1.3 install
recognized by Rail. Nothing is installed or downloaded.

The runner creates a disposable Git project in a visible directory under your
home (Rail rejects /tmp and hidden projects). Its project-specific Rail state
and worktree are removed afterward. No existing session is read or removed.
It starts Rail twice. Each `run --` starts a fresh driver, a loopback-only
chat-completions provider, and the real headless FreeHand executable inside
that sandbox. The second launch resumes the ID printed by the first; it does
not copy the session or inject previous messages into FreeHand. Only the
provider is scripted. This covers neither the interactive UI, a live API,
security/isolation guarantees nor other versions of FreeHand.
"""

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PREFIX = 'RAIL_SESSION_RESULT '
TEST = '''import unittest
from greeting import greeting


class GreetingTest(unittest.TestCase):
    def test_named_greeting(self):
        self.assertEqual(greeting('Rail'), 'Hello, Rail!')
        self.assertEqual(greeting('Ada'), 'Hello, Ada!')
'''
FIXED = 'def greeting(name):\n    return f"Hello, {name}!"\n'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    rail = HERE / 'rail.mjs'
    require(sys.platform == 'linux', 'Linux is required.')
    require(rail.is_file(), f'Normal-mode CLI not ready: {rail} does not exist.')
    node, git = shutil.which('node'), shutil.which('git')
    if not node or not git:
        raise RuntimeError('Place node and git on PATH.')
    proxies = {'http_proxy', 'https_proxy', 'all_proxy', 'claude_code_host_http_proxy_port',
               'claude_code_host_socks_proxy_port'}
    require(not any(v for k, v in os.environ.items() if k.lower() in proxies),
            'Use a proxy-free account/environment, as required by Rail.')

    account_home = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
    with ExitStack() as cleanup:
        tmp = cleanup.enter_context(tempfile.TemporaryDirectory(prefix='rail-session-', dir=account_home))
        root = Path(tmp).resolve()
        project, home, runtime = (root / name for name in ('project', 'home', 'runtime'))
        for path in (project, home, runtime):
            path.mkdir(mode=0o700)
        # Current CLI keys state by the canonical Git project path, not XDG_STATE_HOME.
        state = account_home / '.rail-normal' / hashlib.sha256(os.fsencode(project)).hexdigest()
        require(not state.parent.is_symlink() and not os.path.lexists(state), 'Refusing pre-existing test state')
        def remove_own_state():
            if not state.parent.is_symlink() and state.is_dir() and not state.is_symlink():
                shutil.rmtree(state)
        cleanup.callback(remove_own_state)
        # Allow-list rather than inheriting provider credentials, npm/Git config, agents or proxies.
        env = {'PATH': os.pathsep.join([str(Path(node).parent), str(Path(git).parent), os.defpath]),
               'HOME': str(home), 'XDG_CONFIG_HOME': str(home / '.config'),
               'XDG_DATA_HOME': str(home / '.local/share'), 'XDG_STATE_HOME': str(home / '.local/state'),
               'XDG_CACHE_HOME': str(home / '.cache'), 'XDG_RUNTIME_DIR': str(runtime),
               'LANG': 'C.UTF-8', 'GIT_CONFIG_NOSYSTEM': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
        subprocess.run([git, 'init', '-q', '.'], cwd=project, env=env, check=True)
        shutil.copyfile(HERE / 'fixture-provider.py', project / 'driver.py')
        target = project / 'greeting.py'
        target.write_text('def greeting(name):\n    return name\n', encoding='utf-8')
        (project / 'test_greeting.py').write_text(TEST, encoding='utf-8')

        # Establish the failure before the sandbox sees the project. After the edit,
        # the only process to execute worktree code is FreeHand's tool inside Rail.
        red = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-q', 'test_greeting'],
                             cwd=project, env=env, text=True, capture_output=True, timeout=15)
        require(red.returncode == 1 and 'FAILED (failures=1)' in red.stderr,
                'Fixture did not start with the expected failing assertion: ' + red.stderr)

        def launch(phase, previous=None):
            args = [node, str(rail), 'run', '--', '/usr/bin/python3', '-B', str(project / 'driver.py'), phase]
            if previous is not None:
                args.append(json.dumps(previous))  # fixture expectations, NOT arguments to FreeHand
            p = subprocess.run(args, cwd=project, env=env, stdin=subprocess.DEVNULL,
                               text=True, capture_output=True, timeout=100)
            require(p.returncode == 0, f'{phase} Rail launch exited {p.returncode}:\n{p.stderr[-3500:]}\n{p.stdout[-1000:]}')
            reports = [json.loads(s[len(PREFIX):]) for s in p.stdout.splitlines() if s.startswith(PREFIX)]
            require(len(reports) == 1, f'{phase}: did not receive exactly one verified fixture report')
            return reports[0]

        first = launch('start')
        require(target.read_text(encoding='utf-8') == FIXED, 'FreeHand edit did not reach the host worktree')
        require((project / 'test_greeting.py').read_text(encoding='utf-8') == TEST, 'Fixture test was changed')

        print(f'PASS: FreeHand edited greeting.py and ran its test; saved session {first["id"]}.', flush=True)
        second = launch('resume', first)
        require(second['id'] == first['id'], 'Second launch changed session ID')
        print('PASS: a new Rail launch resumed the same session and sent the prior user and assistant markers.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f'FAIL: {error}')
