"""Local push scope: discover and pin immutable Git targets, never authorize network I/O."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from push_transport import Refused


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
        self._lock = threading.RLock()
        self._epoch = 0
        self._target = None
        self._reply = False
        self._expires = 0

    def prepare(self):
        with self._lock:
            return self._epoch

    def offer(self, target, *, epoch=None, display=None, reply=True):
        with self._lock:
            if epoch is not None and self._epoch != epoch:
                raise Refused('입력이 바뀌어 푸시 제안을 취소했습니다.')
            if (self._target and (self._target != target or
                                  (self._reply and self.clock() < self._expires))):
                raise Refused('이미 표시된 푸시 요청이 있습니다. 교체하려면 먼저 /push cancel을 입력하세요.')
            if display:
                display()
            self._target, self._expires, self._reply = target, self.clock() + 120, reply

    def cancel(self, *, keep_focus=False):
        with self._lock:
            self._epoch += 1
            self._reply = False
            if not keep_focus:
                self._target = None

    def focus(self):
        with self._lock:
            return self._target  # visible scope, not an authorization or expiring ticket

    def offered(self):
        with self._lock:
            return self._target is not None and self._reply

    def take(self, inspect, *, instruction=False):
        with self._lock:
            # Consume before verification, including failed or expired attempts.
            self._epoch += 1
            timely_reply = self._reply and self.clock() < self._expires
            target, self._target, self._reply = self._target, None, False
            if target is None or not (instruction or timely_reply):
                raise Refused('승인할 요청이 없거나 만료됐습니다. /push로 대상을 다시 확인하세요.')
        if inspect(target.repo) != target:
            raise Changed(target.repo)
        return target


class Changed(Refused):
    def __init__(self, repo):
        super().__init__('저장소·원격·브랜치·커밋이 바뀌었습니다. 푸시하지 않았습니다.')
        self.repo = repo


URL = re.compile(r'https://github\.com/[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}')
BRANCH = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,199}')


def git(repo, *args):
    # Local metadata only. Never run a shell or put operation credentials in Git.
    return subprocess.run([os.environ['FH_GIT'], '-C', str(repo), *args],
                          env={**os.environ, 'GIT_ALLOW_PROTOCOL':'', 'GIT_NO_LAZY_FETCH':'1', 'GIT_OPTIONAL_LOCKS':'0'},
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


def startup_focus(root):
    """Suggest, never authorize. Check only the root and ordinary immediate children.
    A bounded or incomplete search is not a signal to pick the first match.
    """
    root = Path(root).resolve()
    repos = [root] if (root/'.git').is_dir() and not (root/'.git').is_symlink() else []
    with os.scandir(root) as entries:
        for i, entry in enumerate(entries):
            if i >= 256 or len(repos) > 8:
                return None
            if not entry.name.startswith('.') and entry.is_dir(follow_symlinks=False):
                child = Path(entry.path)
                if (child/'.git').is_dir() and not (child/'.git').is_symlink():
                    repos.append(child)
    matches = []
    for repo in repos:
        upstream = git(repo, 'rev-parse', '--symbolic-full-name', '@{upstream}')
        if upstream.returncode:
            continue
        target = inspect(repo)
        if upstream.stdout != f'refs/remotes/origin/{target.branch}\n'.encode():
            continue
        # A strict ancestor means at least one unpublished local commit, without a fetch.
        upstream_oid = field(repo, 'rev-parse', '--verify', '@{upstream}^{commit}')
        if upstream_oid != target.oid and git(repo, 'merge-base','--is-ancestor',upstream_oid,target.oid).returncode == 0:
            matches.append(target)
        if len(matches) > 1:
            return None
    return matches[0] if matches else None
