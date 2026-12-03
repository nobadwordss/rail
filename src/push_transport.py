"""One Git smart-HTTP receive-pack transaction. No shell, redirects, ambient Git
credentials or proxy ticket in a child process. Only Git builds the object pack.
"""
import base64
import http.client
import os
from pathlib import Path
import re
import selectors
import ssl
import subprocess
import time
from urllib.parse import unquote, urlsplit


class Refused(Exception):
    pass


ZERO = b'0' * 40
PACK_LIMIT = 32 * 1024 * 1024


def pkt(data):
    return f'{len(data) + 4:04x}'.encode() + data


def lines(data):
    pos = 0
    while data[pos:pos+4] != b'0000':
        head = data[pos:pos+4]
        if not re.fullmatch(b'[0-9a-fA-F]{4}', head):
            break
        n = int(head, 16)
        if not 4 < n <= 65520 or pos + n > len(data):
            break
        yield data[pos+4:pos+n].removesuffix(b'\n')
        pos += n
    if data[pos:] != b'0000':
        raise Refused('잘못된 Git 서버 응답입니다.')


def advertised(data, ref):
    prefix = pkt(b'# service=git-receive-pack\n') + b'0000'
    if not data.startswith(prefix):
        raise Refused('Git receive-pack 광고를 확인하지 못했습니다.')
    old, caps = None, []
    for i, line in enumerate(lines(data[len(prefix):])):
        if not i:
            line, _, capabilities = line.partition(b'\0')
            caps = capabilities.split()
        oid, _, name = line.partition(b' ')
        if not re.fullmatch(b'[0-9a-f]{40}', oid) or not name:
            raise Refused('지원하지 않는 Git ref 광고입니다.')
        if name == ref:
            if old is not None:
                raise Refused('원격 ref가 중복됐습니다.')
            old = oid
    if b'report-status' not in caps:
        raise Refused('원격에서 푸시 성공 여부를 검증할 수 없습니다.')
    return old or ZERO


def graph(target, old, new):
    # The empty gitdir is supplied by the host and not writable by tools. No
    # network, credentials, user config, hooks or mutable project refs here.
    objects = target.repo / '.git/objects'
    if objects.resolve() != objects or not objects.is_dir() or any(os.path.lexists(p) for p in
            (objects/'info/alternates', target.repo/'.git/shallow', target.repo/'.git/info/grafts')):
        raise Refused('별도 오브젝트 저장소 또는 얕은/변형된 Git 기록은 지원하지 않습니다.')
    gitdir = os.environ['FH_PUSH_GRAPH']
    cmd = [os.environ['FH_GIT'], '--git-dir='+gitdir]
    env = dict(PATH='/usr/bin:/bin', LC_ALL='C', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
               GIT_OBJECT_DIRECTORY=str(objects), GIT_NO_REPLACE_OBJECTS='1', GIT_ALLOW_PROTOCOL='')
    if old != ZERO and subprocess.run([*cmd,'merge-base','--is-ancestor',old,new],cwd=gitdir,env=env,
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5).returncode:
        raise Refused('원격이 앞서 있거나 기록이 갈라졌습니다. 강제 푸시하지 않았습니다.')
    revs = new + b'\n' + (b'^' + old + b'\n' if old != ZERO else b'')
    with subprocess.Popen([*cmd,'pack-objects','--stdout','--revs','--quiet','--no-use-bitmap-index'],
            cwd=gitdir,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        try:
            proc.stdin.write(revs); proc.stdin.close()
            out = bytearray()
            deadline = time.monotonic()+30
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,selectors.EVENT_READ)
                while time.monotonic() < deadline and sel.select(max(0,deadline-time.monotonic())):
                    chunk = os.read(proc.stdout.fileno(),65536)
                    if not chunk:
                        if proc.wait(timeout=2)==0 and out.startswith(b'PACK'):
                            return out
                        break
                    out.extend(chunk)
                    if len(out)>PACK_LIMIT:
                        raise Refused('푸시가 32 MiB 한도를 초과합니다. 전송하지 않았습니다.')
            raise Refused('제한 시간 안에 커밋의 Git pack을 만들지 못했습니다.')
        finally:
            proc.kill()


def publish(target, request):
    """The only two allowed requests; no capability to fetch arbitrary URLs."""
    ref = ('refs/heads/' + target.branch).encode('ascii')
    new = target.oid.encode('ascii')
    old = advertised(request(False, None),ref)
    if old == new:
        return '이미 최신'
    pack = graph(target,old,new)
    update = pkt(old + b' ' + new + b' ' + ref + b'\0report-status\n') + b'0000'
    result = list(lines(request(True, update + pack)))
    if result != [b'unpack ok', b'ok ' + ref]:
        raise Refused('원격이 해당 브랜치 갱신을 확인하지 않았습니다. 재시도하지 않습니다.')
    return '원격 갱신 확인'


def transport(target, ticket, token=None):
    proxy = urlsplit(os.environ['HTTPS_PROXY'])
    if proxy.scheme != 'http' or not proxy.username or not proxy.password:
        raise Refused('인증된 SRT HTTPS 프록시가 없습니다.')
    def basic(text):
        return 'Basic '+base64.b64encode(text.encode('ascii')).decode('ascii')
    base = urlsplit(target.url).path
    if not base.endswith('.git'):
        base += '.git'
    def request(post, body):
        # The lease username and optional per-repo token exist only in the
        # protected TUI. No env/argv, disk, tool output, cookies or redirects.
        conn = http.client.HTTPSConnection(proxy.hostname,proxy.port,timeout=12,context=ssl.create_default_context())
        conn.set_tunnel('github.com',443,headers={'Proxy-Authorization':basic(ticket+':'+unquote(proxy.password))})
        kind = 'result' if post else 'advertisement'
        mime = 'application/x-git-receive-pack-'
        headers = {'Accept':mime+kind,'Accept-Encoding':'identity','User-Agent':'git/freehand-srt'}
        if token:
            headers['Authorization'] = basic('x-access-token:'+token)
        if post:
            headers['Content-Type'] = mime+'request'
        try:
            path = '/git-receive-pack' if post else '/info/refs?service=git-receive-pack'
            conn.request('POST' if post else 'GET',base+path,body=body,headers=headers)
            r = conn.getresponse()
            if r.status in (401,403,404):
                raise Refused(f'사용자 승인됨 · 원격 HTTP {r.status}. 저장소 경로·GitHub 인증·쓰기 권한을 확인하세요.')
            if r.status != 200 or r.getheader('Content-Type','').split(';')[0] != mime+kind:
                raise Refused('예상한 Git HTTPS 응답이 아닙니다. 리디렉션이나 재시도 없음.')
            limit = 65536 if post else 2*1024*1024
            data = bytearray(); deadline = time.monotonic()+16
            while time.monotonic() < deadline and len(data) <= limit:
                part = r.read1(min(65536,limit+1-len(data)))
                if not part:
                    return bytes(data)
                data.extend(part)
            raise Refused('원격 Git 응답이 제한을 초과했습니다.')
        finally:
            conn.close()
    return publish(target, request)
