"""Exercise the real TUI/supervisor protocol; substitute only Git's network peer."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_push import Push, intent, tx
import review_client

class Agent:
    tools_gate = pre_bash_hook = None
    def _check_cancel(self): pass
    def tool_bash(self,*args): raise AssertionError('proposal must not run as shell')
    def add_user_context(self,message): print(message,flush=True)

class UI:
    busy = False
    def open(self, directory): self.cwd = directory; self.agent = Agent()
    def menu_commands(self): return {}
    def handle(self,text): pass
    def say(self,text,*args): pass

fixture=Push();fixture.setUp()
try:
    review_client.install(SimpleNamespace(Interactive=UI),Agent)
    u=UI();u.open(fixture.root)
    def send(t,ticket,token):
        assert ticket.startswith('srt.') and not token
        return tx.publish(t,fixture.server)
    with patch.object(intent,'transport',send):
        u.agent.tool_bash({'command':'fh-propose-push nested'},0)
        assert fixture.posts==0
        u.handle('원격 푸시해 명시적 허용임');assert fixture.posts==1
finally:
    fixture.doCleanups()
