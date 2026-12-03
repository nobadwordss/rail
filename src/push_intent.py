"""Foreground FreeHand push decisions. A model can display scope, not authorize a send."""
import http.client
import re
import subprocess

from push_scope import Changed, Pending, git, inspect, locate, startup_focus
from push_transport import Refused, transport


# Match a complete affirmative instruction, not words embedded in a question,
# negation, quote, paste placeholder or request to commit new changes.
PUSH = re.compile(r'(?:(?:좋아|좋습니다)[, ]+)?(?:이제 +)?(?P<commit>커밋 +)?(?:원격(?:에)? +)?푸시(?:하자|해(?: *줘| *주세요)?|하세요|합시다)[.!]?')


APPROVE = {'/push approve', '푸시 허용', '명시적 허용', '명시적으로 허용', '원격 푸시해 명시적 허용임'}


def install(ui, authorize):
    original = ui.Interactive.handle
    open_session = ui.Interactive.open
    menu = ui.Interactive.menu_commands
    ui.Interactive.menu_commands = lambda self: {**menu(self), '/push':'Preview: /push [repo] · Send current HEAD: /push now repo'}

    def show(self, target, epoch, *, reply=True):
        summary = f'{target.url}  {target.refspec}'
        hint = '실행: 푸시하자 | 취소: /push cancel'
        if reply:
            hint += ' | 단순 동의 답변은 2분 유효'
        self._srt_push_pending.offer(target, epoch=epoch, reply=reply, display=lambda: self.say(
            f'[SRT 일반 푸시 · 아직 전송 전] {summary}\n{hint}'))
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
                return show(self, inspect(locate(self.cwd, cmd[len(prefix):].strip() or '.')), epoch)
            except Refused as exc:
                return str(exc)
            except (OSError, UnicodeError, subprocess.TimeoutExpired):
                return '로컬 푸시 대상 확인 실패. 전송하지 않았습니다.'
        self.agent.tool_bash = propose_only
        return result

    ui.Interactive.open = opened

    banner = ui.Interactive.banner
    footer = ui.Interactive.footer_parts

    def initial_status(self):
        banner(self)  # display after transcript replay, never derive intent from it
        try:
            t = startup_focus(self.cwd)
            if t:
                show(self, t, self._srt_push_pending.prepare(), reply=False)
        except (Refused, OSError, UnicodeError, subprocess.TimeoutExpired):
            pass  # optional local status; a failed scan cannot authorize anything

    def footer_with_focus(self):
        head, level, tail = footer(self)
        target = self._srt_push_pending.focus()
        if target:
            who = target.url.removeprefix('https://github.com/').removesuffix('.git')
            tail = f'push: {who}:{target.branch}@{target.oid[:9]} · {tail}'
        return head, level, tail

    ui.Interactive.banner = initial_status
    ui.Interactive.footer_parts = footer_with_focus

    def publish(self, target):
        result = authorize(target, lambda ticket: transport(target, ticket, self._srt_push_login.get(target.url)))
        message = f'SRT {result}: {target.url} {target.refspec}'
        self.say(message)
        self.agent.add_user_context(message)

    def handle(self,text):
        # Read at the interactive input boundary, never from a transcript, tool
        # output, model response, queued text or slash expansion.
        pending = self._srt_push_pending
        line = text.strip()
        directive = PUSH.fullmatch(line)
        explicit = line.startswith('/push now ') and bool(line[len('/push now '):].strip())
        if not directive and line not in APPROVE and line != '/push' and not line.startswith('/push '):
            # A status hint is not a standing approval. Keep it visible across
            # ordinary conversation; qualified/negative push text drops it too.
            pending.cancel(keep_focus=not re.search(r'푸시|push|취소|잠깐|중지|멈춰', text, re.I))
            return original(self,text)
        if line in APPROVE and not line.startswith('/') and not pending.offered():
            return original(self,text)
        if self.busy or '\n' in text or '\r' in text:
            pending.cancel()
            self.say('진행 중인 턴 또는 여러 줄 입력에서는 푸시를 승인하지 않습니다.', 'warn')
            return
        try:
            if explicit:
                # The person, not a model/tool, names the repository in this input.
                named = inspect(locate(self.cwd, line[len('/push now '):].strip()))
                focus = pending.focus()
                pending.cancel()
                if focus and focus.repo == named.repo and focus != named:
                    raise Changed(named.repo)
                if inspect(named.repo) != named:
                    raise Changed(named.repo)
                publish(self, named)
            elif directive or line in APPROVE:
                if directive and not pending.focus():
                    self.say('고정된 푸시 대상이 없습니다. /push now 상대경로 로 저장소를 지정하면 한 번에 보냅니다 (현재 저장소: /push now .).')
                    return
                if not directive and not pending.offered():
                    raise Refused('승인할 푸시 제안이 없습니다.')
                target = pending.take(inspect, instruction=bool(directive))
                if directive and directive['commit']:
                    work = git(target.repo, '-c', 'core.fsmonitor=false', 'status', '--porcelain=v1', '--untracked-files=normal')
                    if work.returncode or work.stdout:
                        raise Refused('미커밋 변경이 있거나 확인할 수 없어 커밋·푸시하지 않았습니다. 기존 HEAD만 보내려면 /push now 상대경로 를 사용하세요.')
                publish(self, target)
            elif line == '/push now':
                raise Refused('저장소를 지정하세요: /push now 상대경로 (현재 저장소: /push now .)')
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
                if secret:
                    show(self, inspect(t.repo), pending.prepare(), reply=False)
            elif line == '/push cancel':
                pending.cancel()
                self.say('푸시 요청 취소.')
            else:
                target = inspect(locate(self.cwd, line[len('/push'):].strip() or '.'))
                pending.cancel()
                show(self, target, pending.prepare())
        except Changed as exc:
            self.say(str(exc), 'warn')
            try:
                show(self, inspect(locate(self.cwd, exc.repo.relative_to(self.cwd))), pending.prepare())
            except (Refused, OSError, ValueError, subprocess.TimeoutExpired):
                pending.cancel()
        except Refused as exc:
            self.say(str(exc),'warn')
        except (OSError, UnicodeError, http.client.HTTPException, subprocess.TimeoutExpired):
            pending.cancel()
            self.say('확인 또는 전송이 완료되지 않았습니다. 원격 상태를 확인하세요. 자동 재시도 없음.', 'warn')
    ui.Interactive.handle = handle
