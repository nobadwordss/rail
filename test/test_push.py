"""Real git receive-pack over an in-process smart-HTTP fixture. No outbound network."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'src'))
import push_intent as intent
import push_transport as tx


def git(repo,*args, data=None):
    return subprocess.run([os.environ['FH_GIT'],'-C',str(repo),*args],input=data,stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,check=True).stdout


class Push(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name); self.repo = self.root/'nested'; self.graph = self.root/'graph'; self.remote = self.root/'remote'
        env = patch.dict(os.environ,dict(FH_GIT=shutil.which('git'), FH_PUSH_GRAPH=str(self.graph),GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null'))
        env.start(); self.addCleanup(env.stop)
        for p,opts in [(self.repo,[]),(self.graph,['--bare']),(self.remote,['--bare'])]:
            p.mkdir();git(p,'init','-q','--template=','-b','main',*opts)
        git(self.repo,'remote','add','origin','https://github.com/example/repo.git')
        self.commit('one'); self.posts=0

    def commit(self,text):
        (self.repo/'data').write_text(text);git(self.repo,'add','data')
        git(self.repo,'-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm',text)
        return intent.inspect(self.repo)

    def server(self,post,body):
        if post:
            self.posts += 1
            return git(self.remote,'receive-pack','--stateless-rpc','.',data=body)
        return tx.pkt(b'# service=git-receive-pack\n')+b'0000'+git(self.remote,'receive-pack','--stateless-rpc','--advertise-refs','.')

    def test_publish_exact_graph_and_ref(self):
        first = intent.inspect(self.repo)
        git(self.repo,'tag','local-tag');git(self.repo,'branch','local-branch')
        self.assertEqual(tx.publish(first,self.server),'원격 갱신 확인')
        self.assertEqual(git(self.remote,'rev-parse','refs/heads/main').decode().strip(),first.oid)
        self.assertEqual(tx.publish(first,self.server),'이미 최신'); self.assertEqual(self.posts,1)
        second = self.commit('two');self.assertEqual(tx.publish(second,self.server),'원격 갱신 확인')
        self.assertEqual(git(self.remote,'show','main:data'),b'two')
        self.assertEqual(git(self.remote,'for-each-ref','--format=%(refname)'),b'refs/heads/main\n')
        with self.assertRaises(intent.Refused): tx.publish(first,self.server)
        self.assertEqual(self.posts,2)

    def test_racing_remote_rejects_old_id(self):
        first = intent.inspect(self.repo);tx.publish(first,self.server);second=self.commit('next')
        def moved(post,body):
            if post:git(self.remote,'update-ref','-d','refs/heads/main')
            return self.server(post,body)
        with self.assertRaises(intent.Refused): tx.publish(second,moved)

    def test_expire_change_consume_and_no_overwrite(self):
        clock=[1];p=intent.Pending(lambda:clock[0]);t=intent.inspect(self.repo);p.offer(t);clock[0]+=120
        with self.assertRaises(intent.Refused):p.take(intent.inspect)
        p.offer(t);self.commit('changed')
        with self.assertRaises(intent.Refused):p.take(intent.inspect)
        with self.assertRaises(intent.Refused):p.take(intent.inspect)
        t=intent.inspect(self.repo);p.offer(t);self.assertEqual(p.take(intent.inspect),t)
        with self.assertRaises(intent.Refused):p.take(intent.inspect)

    def test_cancel_invalidates_proposal_while_git_inspection_is_in_flight(self):
        p = intent.Pending(); epoch = p.prepare(); target = intent.inspect(self.repo)
        p.cancel()
        with self.assertRaises(intent.Refused): p.offer(target, epoch=epoch)
        self.assertFalse(p.offered())

    def test_reject_unsafe_remotes_and_hooks(self):
        for v in ['git@github.com:a/b','https://github.com/a/b?x=y','https://user@github.com/a/b','https://github.com/a/..']:
            git(self.repo,'remote','set-url','origin',v)
            with self.subTest(v=v),self.assertRaises(intent.Refused):intent.inspect(self.repo)
        git(self.repo,'remote','set-url','origin','https://github.com/a/b');git(self.repo,'remote','set-url','--add','--push','origin','https://github.com/a/b');git(self.repo,'remote','set-url','--add','--push','origin','https://github.com/a/c')
        with self.assertRaises(intent.Refused):intent.inspect(self.repo)
        git(self.repo,'config','--unset-all','remote.origin.pushurl');git(self.repo,'config','core.hooksPath','custom')
        with self.assertRaises(intent.Refused):intent.inspect(self.repo)
        with self.assertRaises(intent.Refused):intent.locate(self.root,'../nested')
        with self.assertRaises(intent.Refused):intent.locate(self.root,str(self.repo))

    def console(self):
        class UI:
            busy=False
            def __init__(this):this.cwd=self.root;this.notes=[];this.context=[]
            def menu_commands(this): return {}
            def banner(this): pass
            def footer_parts(this): return 'model',None,'info'
            def open(this,d):this.agent=SimpleNamespace(tool_bash=lambda *a:'ordinary tool', add_user_context=this.context.append,
                    tools_gate=None,pre_bash_hook=None,_check_cancel=lambda:None)
            def handle(this,text):return 'ordinary input'
            def say(this,text,*a):this.notes.append(text)
        calls=[]
        dispatch=intent.install(SimpleNamespace(Interactive=UI),lambda t,send:(calls.append(t),send('private'))[1]);u=UI();u.open(self.root)
        normal=u.handle
        u.handle=lambda text: None if dispatch(u,text) else normal(text)
        return u,calls

    def track_ahead(self):
        git(self.repo, 'update-ref', 'refs/remotes/origin/main', intent.inspect(self.repo).oid)
        git(self.repo, 'branch','--set-upstream-to=origin/main','main')
        return self.commit('two')

    def test_first_direct_request_after_resume_uses_visible_target(self):
        target=self.track_ahead();u,calls=self.console();u.banner()
        self.assertIn(target.oid,u.notes[-1]);self.assertIn('example/repo:main',u.footer_parts()[2]);self.assertEqual(calls,[])
        u.handle('되었나?');u.handle('명시적 허용')  # an unrelated reply is not a push instruction
        self.assertEqual(calls,[])
        with patch.object(intent,'transport',lambda t,*_:tx.publish(t,self.server)):
            u.handle('좋아 이제 커밋 푸시하자');u.handle('좋아 이제 커밋 푸시하자')
        self.assertEqual(calls,[target]);self.assertEqual(self.posts,1);self.assertNotIn('push:',u.footer_parts()[2])

    def test_pause_expired_dirty_and_changed_never_publish(self):
        self.track_ahead();u,calls=self.console();u.banner();u.handle('푸시 허용 (아니 잠깐만)');u.handle('푸시하자')
        self.assertEqual(calls,[])
        u.banner();changed=self.commit('new');u.handle('커밋 푸시하자');self.assertEqual(calls,[])
        self.assertIn(changed.oid,u.notes[-1]);(self.repo/'data').write_text('uncommitted')
        u.handle('커밋 푸시하자');self.assertIn('미커밋',u.notes[-1]);self.assertEqual(calls,[])
        clock=[0];u._srt_push_pending=intent.Pending(lambda:clock[0]);u.banner();clock[0]=121
        # A displayed target is not an expiring permission; a fresh imperative
        # rechecks it. A bare acknowledgement is never enough for startup status.
        u.handle('푸시 허용');self.assertEqual(calls,[])
        with patch.object(intent,'transport',lambda t,*_:tx.publish(t,self.server)):
            u.handle('푸시하자')
        self.assertEqual(calls,[changed])

    def test_no_guess_for_multiple_repos_named_selection_is_the_instruction(self):
        target=self.track_ahead();shutil.copytree(self.repo,self.root/'other')
        u,calls=self.console();u.banner();self.assertIsNone(u._srt_push_pending.focus());u.handle('좋아 이제 커밋 푸시하자')
        self.assertFalse(calls);self.assertIn('/push now',u.notes[-1]);u.handle('/push now');self.assertFalse(calls)
        with patch.object(intent,'transport',lambda t,*_:tx.publish(t,self.server)):
            u.handle('/push now nested')
        self.assertEqual(calls,[target]);self.assertEqual(self.posts,1)

    def test_no_approval_from_negation_quote_busy_or_tool(self):
        self.track_ahead();u,calls=self.console()
        for text in ('커밋 푸시하자?', '푸시하지 마', '“커밋 푸시하자”', '푸시 허용 (잠깐만)',
                     '푸시하자\n취소', '검사가 끝나면 푸시해', '[Pasted text #1 +2 lines]'):
            u.banner();u.handle(text);self.assertFalse(calls,text)
        u.banner();u.busy=True;u.handle('푸시하자');u.busy=False;self.assertFalse(calls)
        self.assertEqual(u.agent.tool_bash({'command':'/push now nested'},0),'ordinary tool');self.assertFalse(calls)

    def test_foreground_only_real_git(self):
        u,calls=self.console()
        propose=lambda:u.agent.tool_bash({'command':'fh-propose-push nested'},0)
        with patch.object(intent,'transport',lambda target,ticket,token:tx.publish(target,self.server)):
            self.assertEqual(u.agent.tool_bash({'command':'푸시 허용'},0),'ordinary tool');propose()
            u.handle('이건 허용이 아님');u.handle('푸시 허용');self.assertFalse(calls)
            propose();u.busy=True;u.handle('푸시 허용');u.busy=False;u.handle('푸시 허용');self.assertFalse(calls)
            propose();self.assertIn('이미 표시',propose());u.handle('원격 푸시해 명시적 허용임');u.handle('푸시 허용')
            self.assertEqual(len(calls),1);self.assertEqual(len(u.context),1);self.assertEqual(self.posts,1)

    def test_https_routes_headers_and_redirect(self):
        t = intent.inspect(self.repo); calls=[]; fixture=self
        class Connection:
            def __init__(self, host, port, **opts):
                fixture.assertEqual((host,port),('127.0.0.1',3128))
            def set_tunnel(self,host,port,headers):
                fixture.assertEqual((host,port),('github.com',443));fixture.assertIn('Proxy-Authorization',headers)
            def request(self,method,path,body,headers):
                calls.append((method,path));self.post=method=='POST'
                fixture.assertEqual(headers['Authorization'],'Basic eC1hY2Nlc3MtdG9rZW46Zml4dHVyZQ==')
                fixture.assertNotIn('Proxy-Authorization',headers)
                self.body=fixture.server(self.post,body)
            def getresponse(self):return self
            status=200
            def getheader(self,*_):return 'application/x-git-receive-pack-'+('result' if self.post else 'advertisement')
            def read1(self,n):out,self.body=self.body[:n],self.body[n:];return out
            def close(self):pass
        with patch.dict(os.environ,{'HTTPS_PROXY':'http://srt:fixture@127.0.0.1:3128'}), patch.object(tx.http.client,'HTTPSConnection',Connection):
            self.assertEqual(tx.transport(t,'private','fixture'),'원격 갱신 확인')
            self.assertEqual(calls,[('GET','/example/repo.git/info/refs?service=git-receive-pack'),('POST','/example/repo.git/git-receive-pack')])
            Connection.status=301
            with self.assertRaises(intent.Refused):tx.transport(t,'private','fixture')
            self.assertEqual(len(calls),3)

    def test_bad_response_never_reports_success(self):
        target=intent.inspect(self.repo)
        for data in [b'',b'0001',tx.pkt(b'unpack ok\n')+tx.pkt(b'ok refs/heads/other\n')+b'0000']:
            with self.subTest(data=data),self.assertRaises(intent.Refused):
                tx.publish(target,lambda post,b:data if post else self.server(False,None))

if __name__=='__main__':unittest.main()
