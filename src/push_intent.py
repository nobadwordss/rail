"""Foreground push decisions. A model may propose; only direct TUI input can consume."""
from dataclasses import dataclass
import os
import http.client
from pathlib import Path
import re
import subprocess
import threading
import time

from push_transport import Refused, transport


@dataclass(frozen=True)
class Target:
    repo: Path
    url: str
    branch: str
    oid: str

    @property
    def refspec(self):
        return f'{self.oid}:refs/heads/{self.branch}'


class Pending:
    """One displayed proposal shared by the TUI and its tool worker."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._lock = threading.Lock()
        self._epoch = 0
        self._target = None
        self._expires = 0

    def prepare(self):
        with self._lock:
            return self._epoch

    def offer(self, target, *, epoch=None, display=None):
        with self._lock:
            if epoch is not None and self._epoch != epoch:
                raise Refused('입력이 바뀌어 푸시 제안을 취소했습니다.')
            if self._target and self.clock() < self._expires:
                raise Refused('이미 표시된 푸시 요청이 있습니다. 교체하려면 먼저 /push cancel을 입력하세요.')
            if display:
                display()
            self._target, self._expires = target, self.clock() + 120

    def cancel(self):
        with self._lock:
            self._epoch += 1
            self._target = None

    def offered(self):
        with self._lock:
            return self._target is not None

    def take(self, inspect):
        with self._lock:
            # Consume before verification, including failed or expired attempts.
            self._epoch += 1
            target, self._target = self._target, None
            if target is None or self.clock() >= self._expires:
                raise Refused('승인할 요청이 없거나 만료됐습니다. /push로 대상을 다시 확인하세요.')
        if inspect(target.repo) != target:
            raise Refused('저장소·원격·브랜치·커밋이 바뀌었습니다. 푸시하지 않았습니다.')
        return target


URL = re.compile(r'https://github\.com/[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}')
BRANCH = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,199}')


def git(repo, *args):
    # Local metadata only. Never run a shell or put operation credentials in Git.
    return subprocess.run([os.environ['FH_GIT'], '-C', str(repo), *args],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=5, check=False)


def field(repo, *args):
    result = git(repo, *args)
    if result.returncode or not result.stdout.endswith(b'\n'):
        raise Refused('Git 저장소·현재 브랜치·origin을 확인할 수 없습니다.')
    return result.stdout[:-1].decode('utf-8', 'strict')


def locate(root, name):
    root = Path(root).resolve()
    arg = Path(name or '.')
    if arg.is_absolute() or '..' in arg.parts or any(ord(c) < 32 or ord(c) == 127 for c in str(arg)):
        raise Refused('현재 프로젝트 안의 상대 경로만 쓸 수 있습니다.')
    repo = (root / arg).resolve(strict=True)
    if not repo.is_relative_to(root) or not (repo / '.git').is_dir() or (repo/'.git').is_symlink():
        raise Refused('프로젝트 안의 일반 Git 저장소 루트를 지정하세요.')
    return repo


def inspect(repo):
    if repo.resolve() != repo or (repo/'.git').is_symlink() or not (repo/'.git').is_dir():
        raise Refused('저장소 경로가 변경됐습니다.')
    url = field(repo, 'remote', 'get-url', '--push', '--all', 'origin')
    ref = field(repo, 'symbolic-ref', '--quiet', 'HEAD')
    if not ref.startswith('refs/heads/'):
        raise Refused('로컬 브랜치를 체크아웃한 상태에서만 승인할 수 있습니다.')
    branch = ref[len('refs/heads/') :]
    oid = field(repo, 'rev-parse', '--verify', 'HEAD^{commit}')
    if (not URL.fullmatch(url) or url.rsplit('/',1)[-1] in {'.','..','.git'} or
        not BRANCH.fullmatch(branch) or git(repo,'check-ref-format','refs/heads/'+branch).returncode or
        not re.fullmatch('[0-9a-f]{40}',oid)):
        raise Refused('단일 GitHub HTTPS origin, 일반 브랜치, 전체 SHA-1 커밋이 필요합니다.')
    # A detached transfer must not silently skip hooks or repository-specific push policies.
    names = git(repo,'config','--local','--no-includes','--name-only','--list','-z')
    if names.returncode or any(n.startswith((b'include.',b'includeif.',b'url.',b'push.',b'http.',b'credential.'))
            or n in (b'core.hookspath', b'remote.origin.mirror', b'remote.origin.push', b'remote.origin.receivepack', b'extensions.worktreeconfig')
            for n in names.stdout.lower().split(b'\0')) or os.path.lexists(repo/'.git/hooks/pre-push'):
        raise Refused('별도 Git 전송 설정이나 pre-push 훅이 있어 이 기능 대신 일반 Git을 사용해야 합니다.')
    return Target(repo,url,branch,oid)


APPROVE = {'/push approve', '푸시 허용', '명시적 허용', '명시적으로 허용', '원격 푸시해 명시적 허용임'}


def install(ui, authorize):
    original = ui.Interactive.handle
    open_session = ui.Interactive.open
    menu = ui.Interactive.menu_commands
    ui.Interactive.menu_commands = lambda self: {**menu(self), '/push':'Preview a one-time Git push (/push [relative repo])'}

    def offer(self, name, epoch):
        target = inspect(locate(self.cwd, name))
        summary = f'{target.url}  {target.refspec}'
        self._srt_push_pending.offer(target, epoch=epoch, display=lambda: self.say(
            f'[SRT 일반 푸시 · 아직 전송 전] {summary}\n다음 입력: 푸시 허용 | 취소: /push cancel (2분 유효)'))
        return f'제안 표시됨: {summary}. 아직 승인·전송되지 않았습니다.'

    def opened(self, directory):
        result = open_session(self, directory)
        self._srt_push_pending = Pending()
        self._srt_push_login = {}  # private, per repository and process
        tool = self.agent.tool_bash

        def propose_only(args, turn):
            cmd = args.get('command', '')
            prefix = 'fh-propose-push'
            if not isinstance(cmd,str) or not (cmd == prefix or cmd.startswith(prefix+' ')):
                return tool(args, turn)
            try:
                epoch = self._srt_push_pending.prepare()
                gate = self.agent.tools_gate
                while gate is not None and not gate.wait(.2):
                    self.agent._check_cancel()
                self.agent._check_cancel()
                if self.agent.pre_bash_hook and self.agent.pre_bash_hook(cmd):
                    return '로컬 정책이 푸시 제안을 거절했습니다.'
                # A proposal is never a shell command or a network request.
                return offer(self, cmd[len(prefix):].strip() or '.', epoch)
            except Refused as exc:
                return str(exc)
            except (OSError, UnicodeError, subprocess.TimeoutExpired):
                return '로컬 푸시 대상 확인 실패. 전송하지 않았습니다.'
        self.agent.tool_bash = propose_only
        return result

    ui.Interactive.open = opened

    def handle(self,text):
        # Read at the interactive input boundary, never from a transcript, tool
        # output, model response, queued text or slash expansion.
        pending = self._srt_push_pending
        line = text.strip()
        if line in APPROVE and not line.startswith('/') and not pending.offered():
            return original(self,text)
        if line not in APPROVE and line != '/push' and not line.startswith('/push '):
            pending.cancel()
            return original(self,text)
        if self.busy or '\n' in text or '\r' in text:
            pending.cancel()
            self.say('진행 중인 턴 또는 여러 줄 입력에서는 푸시를 승인하지 않습니다.', 'warn')
            return
        try:
            if line in APPROVE:
                target = pending.take(inspect)
                result = authorize(target,lambda ticket: transport(target,ticket,self._srt_push_login.get(target.url)))
                message = f'SRT {result}: {target.url} {target.refspec}'
                self.say(message)
                self.agent.add_user_context(message)
            elif line == '/push login' or line.startswith('/push login '):
                pending.cancel()
                t = inspect(locate(self.cwd,line[len('/push login'):].strip() or '.'))
                secret = self.secret('GitHub 저장소 인증 (세션 메모리에만 보관)', t.url+' · 빈 입력은 저장된 인증 삭제. 대화창에는 입력하지 마세요.')
                if secret is not None:
                    self._srt_push_login.pop(t.url,None)
                    if secret:
                        if not re.fullmatch('[A-Za-z0-9_]{8,255}',secret):
                            raise Refused('지원하지 않는 인증 형식입니다.')
                        self._srt_push_login[t.url] = secret
                self.say('인증 입력 종료. 푸시를 승인하거나 실행하지 않았습니다.')
            elif line == '/push cancel':
                pending.cancel()
                self.say('푸시 요청 취소.')
            else:
                offer(self, line[len('/push'):].strip() or '.', pending.prepare())
        except Refused as exc:
            self.say(str(exc),'warn')
        except (OSError, UnicodeError, http.client.HTTPException, subprocess.TimeoutExpired):
            pending.cancel()
            self.say('확인 또는 전송이 완료되지 않았습니다. 원격 상태를 확인하세요. 자동 재시도 없음.', 'warn')
    ui.Interactive.handle = handle
