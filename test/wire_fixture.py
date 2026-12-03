import base64,sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str((Path(__file__).resolve().parents[1] / 'src')))
import review_client as r
class UI:
    busy=False
    def handle(self,text): pass
    def expand_pastes(self,text):return text
class Agent:
    tools_gate=pre_bash_hook=post_bash_hook=None
    def _check_cancel(self):pass
    def tool_bash(self,args,k):raise AssertionError('not intercepted')
def fake(target,proxy,username):
    assert target=='https://www.iana.org/domains/reserved' and proxy=='http://srt:fixture@127.0.0.1:3128'
    print(base64.b64decode(username.removeprefix('srt.')).decode(),flush=True)
    return 0,'fixture'
r.install(SimpleNamespace(Interactive=UI),Agent);r.public_lookup=fake
UI().handle('Please check IANA documentation about reserved domains.')
assert 'fixture' in Agent().tool_bash({'command':'fh-read https://www.iana.org/domains/reserved'},0)
