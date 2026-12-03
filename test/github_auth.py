"""Manual live acceptance test. Run INSIDE the new launcher AFTER pasting the GitHub link.
No secrets, existing repository, real update, or interactive credential prompt used.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import sys


def main():
    if not os.environ.get('FH_SRT_STATUS') or os.environ.get('GIT_TERMINAL_PROMPT') != '0':
        sys.exit('Run inside the launcher, not a normal host terminal.')
    url = 'https://github.com/microsoft/FreeHand'
    issue = subprocess.run(['/usr/bin/curl', '-qfsS', '--max-time','20','-o','/dev/null','-w','%{http_code}',url+'/issues/32'],capture_output=True)
    if issue.returncode or issue.stdout != b'200': sys.exit('INCONCLUSIVE: issue did not return HTTP 200 on github.com.')
    with tempfile.TemporaryDirectory(dir='.') as d:
        def git(*args):
            return subprocess.run(['/usr/bin/git','-C',d,*args],stdin=subprocess.DEVNULL,capture_output=True,
                                  timeout=30,env={**os.environ,'LC_ALL':'C'})
        git('init','-q').check_returncode()
        git('-c','user.name=Probe','-c','user.email=probe@invalid','-c','commit.gpgsign=false','commit','--allow-empty','-qm','local probe').check_returncode()
        r=git('push','--dry-run','--no-verify',url+'.git','HEAD:refs/heads/freehand-srt-auth-probe')
        if r.returncode and any(s in r.stderr.lower() for s in (b'terminal prompts disabled',b'authentication failed')):
            print('PASS: public issue HTTP 200; HTTPS git push --dry-run failed at authentication. No ref sent.')
        else:
            sys.exit('NOT PASSED: expected authentication failure (not a proxy 403, timeout, or permission-only denial).')

if __name__=='__main__':main()
