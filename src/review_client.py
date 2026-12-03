"""Protected channel for public document review and explicit one-shot publication."""
import base64
import ctypes
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import http.client
import ssl
import threading
import time
from urllib.parse import unquote, urlsplit

PATTERN=re.compile(r'(?:fh-read |(?:/usr/bin/)?curl (?:-fsS )?)(https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9_/.~-]*)?)')


def public_lookup(target, proxy_url, lease_user=None):
    """Keep the single-command proxy credential inside the protected TUI process."""
    proxy, target = urlsplit(proxy_url), urlsplit(target)
    if proxy.scheme != 'http' or not proxy.password or not proxy.username:
        raise ValueError('Authenticated SRT proxy required')
    user = lease_user or unquote(proxy.username)
    auth = base64.b64encode(f'{user}:{unquote(proxy.password)}'.encode()).decode()
    connection = http.client.HTTPSConnection(proxy.hostname, proxy.port, timeout=12,
                                              context=ssl.create_default_context())
    connection.set_tunnel(target.hostname, 443, headers={'Proxy-Authorization': 'Basic ' + auth})
    deadline = time.monotonic() + 12
    try:
        connection.request('GET', target.path or '/', headers={'Accept-Encoding': 'identity'})
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            return 22, f'HTTP {response.status}'
        body = bytearray()
        while len(body) < 40001:
            if time.monotonic() >= deadline:
                raise TimeoutError()
            chunk = response.read1(min(8192, 40001 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
        result = body[:40000].decode('utf-8', 'replace')
        if len(body) > 40000:
            result += '\n[output truncated]'
        return 0, result
    finally:
        connection.close()


def install(ui, Agent):
    # Bootstrap stdin is a one-shot key pipe; stderr is a dedicated frame channel.
    # Both survive bwrap only through stdio. No tool inherits either descriptor.
    if ctypes.CDLL(None,use_errno=True).prctl(4,0,0,0,0)!=0: raise RuntimeError('cannot protect review bootstrap')
    key=b''
    while len(key)<32:
        b=os.read(0,32-len(key))
        if not b:break
        key+=b
    if len(key)!=32: raise RuntimeError('review bootstrap failed')
    incoming=os.dup(0) if os.environ.get('FH_IMAGE_INPUT') == '1' else None
    wire=os.dup(2);os.set_inheritable(wire,False);os.dup2(1,0);os.dup2(1,2)
    if incoming is not None:
        from image_input import install as install_image
        install_image(ui, key, wire, incoming)
    def request_resume(session_id):
        message = ('resume:' + session_id).encode('ascii')
        signature = hmac.new(key, message, hashlib.sha256).hexdigest()
        os.write(wire, f'FH-RESUME {session_id} {signature}\n'.encode('ascii'))

    reads = os.environ.get('FH_REVIEW') == '1'
    if not reads and not os.environ.get('FH_PUSH_GRAPH'):
        return request_resume
    state={'msg':'','epoch':0,'seq':0};lock=threading.Lock();original=ui.Interactive.handle;tool=Agent.tool_bash
    reply=Path(os.environ['FH_SRT_STATUS']).with_name('review-reply')
    def handle(self,text):
        state['epoch']+=1;state['msg']=''
        # Only direct physical TUI input, not slash expansion, tools, files, images, transcript or summaries.
        if dispatch_push and dispatch_push(self,text):
            return None
        if reads and not self.busy and text.strip() and not text.lstrip().startswith(('/','!','@')):
            user=self.expand_pastes(text);state['msg']=user if len(user)<=2048 and '[Image #' not in user else ''
        return original(self,text)
    def mac(b):return hmac.new(key,b,hashlib.sha256).hexdigest()
    def emit(op,**fields):
        state['seq']+=1;seq=state['seq'];b=base64.b64encode(json.dumps(dict(seq=seq,op=op,**fields),ensure_ascii=False).encode())
        frame=b'FH2 '+mac(b).encode()+b' '+b+b'\n';offset=0
        while offset<len(frame):offset+=os.write(wire,frame[offset:])
        return seq
    def publish(target, send):
        from push_intent import Refused
        # Serialize with reads: single signed sequence and reply slot per launch.
        with lock:
            seq = emit('publish', target=dict(url=target.url, branch=target.branch, oid=target.oid))
            deadline = time.monotonic() + 5
            try:
                while time.monotonic() < deadline:
                    try:
                        v = json.loads(reply.read_text())
                    except (FileNotFoundError, ValueError):
                        v = {}
                    if v.get('seq') == seq:
                        if v.get('decision') != 'allow':
                            raise Refused('사용자는 승인했지만 네트워크 정책이 이 전송을 허용하지 않았습니다.')
                        name = 'srt.' + base64.b64encode(mac(f'lease:{seq}'.encode()).encode()).decode()
                        return send(name)
                    time.sleep(.05)
                raise Refused('푸시 전용 네트워크 승인이 만료됐습니다. 전송하지 않았습니다.')
            finally:
                emit('end',call=seq)
    def bash(self,args,k):
        command=args.get('command','');m=PATTERN.fullmatch(command) if isinstance(command,str) else None
        if not m or len(command)>640:return tool(self,args,k)
        with lock:
            gate=self.tools_gate
            while gate is not None and not gate.wait(.2):self._check_cancel()
            if self.pre_bash_hook:
                blocked=self.pre_bash_hook(command)
                if blocked:return 'bash: blocked by hook: '+str(blocked)
            self._check_cancel()
            epoch=state['epoch'];message=state['msg']
            if message.startswith('fh-read '):
                state['msg']=''  # literal one-read instruction, including denied attempts
            seq=emit('read',command=command,message=message);deadline=time.monotonic()+16
            try:
                while time.monotonic()<deadline:
                    self._check_cancel()
                    if epoch!=state['epoch']:return 'Network review cancelled: user input changed.'
                    try:v=json.loads(reply.read_text())
                    except (FileNotFoundError,ValueError):v={}
                    if v.get('seq')==seq:break
                    time.sleep(.05)
                else:return 'Network review timed out. No connection made.'
                if v.get('decision') not in ('rule','allow'):return 'Network review: '+v.get('reason','Not approved.')
                # Do not dispatch through a shell or honor .curlrc, netrc, cookies, redirects or arbitrary flags.
                name = None
                if v['decision'] == 'allow':
                    name = 'srt.' + base64.b64encode(mac(f'lease:{seq}'.encode()).encode()).decode()
                self._check_cancel()
                if epoch != state['epoch']:
                    return 'Network review cancelled: user input changed.'
                start = time.monotonic()
                rc, output = public_lookup(m[1], os.environ['HTTPS_PROXY'], name)
                if self.post_bash_hook:
                    self.post_bash_hook(command, rc, time.monotonic() - start)
                self._check_cancel()
                return output + f'\n[exit {rc}]'
            except (OSError, ValueError, http.client.HTTPException):
                return 'Reviewed lookup failed; no retry.'
            finally:emit('end',call=seq)
    dispatch_push = None
    if reads:
        Agent.tool_bash=bash
    if os.environ.get('FH_PUSH_GRAPH'):
        from push_intent import install as install_push
        dispatch_push = install_push(ui, publish)
    ui.Interactive.handle = handle
    return request_resume
