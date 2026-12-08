"""Fedora integration tests. No ambient credentials, host config, or remote writes."""
import os
import pathlib
import pwd
import subprocess
import socket
import tempfile
import unittest

P = pathlib.Path
ROOT = P(__file__).resolve().parents[1]
CLI = ROOT / 'core/exec.mjs'
HOME = P(pwd.getpwuid(os.getuid()).pw_dir)
ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'GIT_CONFIG_NOSYSTEM': '1',
       'GIT_CONFIG_GLOBAL': '/dev/null'}


class Core(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='rail-core-test-', dir=HOME)
        self.addCleanup(self.temp.cleanup)
        self.base = P(self.temp.name)
        self.repo = self.base / 'project with spaces'
        self.repo.mkdir()
        subprocess.run(['/usr/bin/git', 'init', '-q', '--template=', '.'], cwd=self.repo, env=ENV, check=True)
        (self.repo / '.git/hooks').mkdir()

    def run_tool(self, *argv, mode='normal', cwd=None, env=None, stdin=''):
        return subprocess.run(['/usr/bin/node', CLI, '--mode', mode, '--', *argv],
                              cwd=cwd or self.repo, env={**ENV, **(env or {})},
                              input=stdin, text=True, capture_output=True, timeout=45)

    def test_edit_and_test_with_literal_argv_and_pipes(self):
        result = self.run_tool('/usr/bin/python3', '-I', '-c',
                               "import os,sys,pathlib as p; assert sys.argv[1] == \"a' ; $x\"; "
                               "assert os.environ.get('RAIL_TEST_UNUSED') is None; "
                               "assert p.Path.home()!=p.Path(sys.argv[2]); "
                               "p.Path('change').write_text(sys.stdin.read()); print(p.Path('change').read_text())",
                               "a' ; $x", str(HOME), env={'RAIL_TEST_UNUSED':'unrelated'}, stdin='edited')
        self.assertEqual((result.returncode, result.stdout), (0, 'edited\n'), result.stderr)
        self.assertEqual((self.repo/'change').read_text(), 'edited')
        test = self.run_tool('sh','-c','test "$(cat change)" = edited')
        self.assertEqual(test.returncode,0,test.stderr)


    def test_writes_reads_git_and_sockets(self):
        private = self.base/'private.txt'
        private.write_text('not public')
        hook = self.repo/'.git/hooks/pre-commit'
        hook.write_text('fixture, not an executable')
        git_config = (self.repo/'.git/config').read_bytes()
        sock = self.repo/'host.sock'  # deliberately visible as a pathname
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(sock)); listener.listen(1)
            result = self.run_tool('/usr/bin/python3', '-I', '-c', '''
import errno, os, socket, sys
from pathlib import Path as P
allowed = (errno.EACCES,errno.ENOENT,errno.EROFS,errno.EPERM,errno.ENOTDIR)
for label, fn in [('sibling read',lambda:P(sys.argv[1]).read_bytes()),('sibling write',lambda:P(sys.argv[1]).open('r+b')),
           ('git config',lambda:P('.git/config').open('ab')),('git hook',lambda:P('.git/hooks/pre-commit').open('ab')),
           ('git index',lambda:P('.git/index.lock').touch())]:
    try: fn()
    except OSError as e: assert e.errno in allowed,e
    else: raise AssertionError('unexpected access: '+label)
try: socket.socket(socket.AF_UNIX).connect('host.sock')
except PermissionError: pass
else: raise AssertionError('host socket accessible')
''', str(private))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(private.read_text(), 'not public')
        self.assertEqual(hook.read_text(), 'fixture, not an executable')
        self.assertEqual((self.repo/'.git/config').read_bytes(), git_config)

    def test_git_stage_refused(self):
        (self.repo/'one').write_text('fixture')
        result = self.run_tool('git','add','--','one')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('index.lock', result.stderr)
        self.assertFalse((self.repo/'.git/index').exists())

    def test_strict_readonly_project_and_writable_scratch(self):
        fixture = self.repo/'fixture'
        fixture.write_text('original')
        r = self.run_tool('python3','-I','-c', '''
import errno,os,pathlib
p=pathlib.Path('fixture'); assert p.read_text()=='original'
try: p.open('r+b')
except OSError as e: assert e.errno in (errno.EROFS,errno.EPERM,errno.EACCES), e
else: raise AssertionError('strict allowed a worktree write')
(pathlib.Path(os.environ['TMPDIR'])/'test').write_text('private')
''',mode='strict')
        self.assertEqual(r.returncode,0,r.stderr)

    def test_first_argument_is_a_command_not_an_env_assignment(self):
        r = self.run_tool('NOT_A_COMMAND=value','true')
        self.assertNotEqual(r.returncode,0)

    def test_exit_code_and_stderr(self):
        r = self.run_tool('sh','-c','printf diagnostic >&2; exit 37')
        self.assertEqual((r.returncode,r.stderr),(37,'diagnostic'))

    def test_private_proxy_denied_in_normal(self):
        # Require an explicit policy refusal, not a timeout or a failed TLS handshake.
        result = self.run_tool('curl','-q','--noproxy','','--silent','--show-error','--max-time','5',
                               'https://10.0.0.1/')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('403',result.stderr)

    def test_strict_and_medium_deny_unlisted(self):
        for mode in ['strict','medium']:
            with self.subTest(mode=mode):
                result = self.run_tool('curl','-q','--noproxy','','-sS','--max-time','5',
                                       'https://example.org/', mode=mode)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('403',result.stderr)

    @unittest.skipUnless(os.getenv('RAIL_TEST_PUBLIC')=='1','set RAIL_TEST_PUBLIC=1 for read-only public GETs')
    def test_verified_tls_docs_and_pinned_package(self):
        for url, needle in [('https://docs.python.org/3/', 'Python'),
                            ('https://registry.npmjs.org/is-number/7.0.0','"version":"7.0.0"')]:
            with self.subTest(url=url):
                result = self.run_tool('curl','-q','--proto','=https','-fsS','--max-time','15',url)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertIn(needle,result.stdout)
        # Read a pinned public package into ephemeral scratch, inspect its manifest;
        # no installation, package scripts, npm configuration, or remote mutation.
        result = self.run_tool('bash','-c', '''set -euo pipefail
curl -q --proto '=https' -fsS --max-time 15 https://registry.npmjs.org/is-number/-/is-number-7.0.0.tgz -o "$TMPDIR/package.tgz"
tar -xOzf "$TMPDIR/package.tgz" package/package.json | python3 -I -c 'import json,sys;p=json.load(sys.stdin);assert (p["name"],p["version"])==("is-number","7.0.0")'
''')
        self.assertEqual(result.returncode,0,result.stderr)

    def test_refuse_workspace_and_invalid_mode(self):
        for cwd in [HOME,ROOT,ROOT/'normal',ROOT.parent,self.base]:
            with self.subTest(cwd=cwd):
                r = self.run_tool('true',cwd=cwd)
                self.assertNotEqual(r.returncode,0)
                self.assertIn('rail-core:',r.stderr)
        r = self.run_tool('true',mode='unknown')
        self.assertNotEqual(r.returncode,0)
        self.assertIn('usage:',r.stderr)

    @unittest.skipUnless(os.getenv('RAIL_TEST_PUBLIC')=='1','read-only requests to the npm registry')
    def test_empty_cache_npm_install_and_require(self):
        result=self.run_tool('npm','install','--ignore-scripts','--no-audit','--no-fund','--fetch-retries=0',
                             '--registry=https://registry.npmjs.org/', 'is-number@7.0.0')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue((self.repo/'node_modules/is-number/package.json').is_file())
        result=self.run_tool('node','-e',"if(!require('is-number')(42))process.exit(1)")
        self.assertEqual(result.returncode,0,result.stderr)

    def test_relocated_agent_directory_cannot_be_granted(self):
        fixture = self.repo/'agent-fixture'
        fixture.mkdir()
        r = self.run_tool('true',env={'PI_CODING_AGENT_DIR':str(fixture)})
        self.assertNotEqual(r.returncode,0)
        self.assertIn('overlap',r.stderr)

    def test_empty_git_directory_is_not_a_project(self):
        fake = self.base/'empty repo'
        (fake/'.git').mkdir(parents=True)
        r = self.run_tool('true',cwd=fake)
        self.assertNotEqual(r.returncode,0)
        self.assertIn('Git',r.stderr)

    def test_refuse_relocated_fixture_overlap(self):
        fixture = self.repo/'fixture.txt'
        fixture.write_text('ordinary fixture')
        r = self.run_tool('true',env={'NETRC':str(fixture)})
        self.assertNotEqual(r.returncode,0)
        self.assertIn('overlap',r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
