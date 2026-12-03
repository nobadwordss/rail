# srt-auto

srt-auto는 Anthropic Sandbox Runtime(SRT)에 규칙 기반 네트워크 정책과 선택형 AI 자동 심사를 더하는 프로젝트다. Bash에서 `srt freehand`와 `srt pi`는 같은 네트워크 정책과 리뷰어를 사용한다. `srt codex` 등 다른 명령은 기본 SRT로 전달된다.

## 설치와 실행

일반 사용자 Linux 계정에서 실행한다. Bash, Node 22.12 이상, Python 3, Git, SRT 0.0.83, Python 콘솔 스크립트로 설치한 FreeHand 0.1.1이 필요하다. 설치에는 GNU coreutils·diffutils와 util-linux의 flock을 사용한다. 호스트에 SRT용 bubblewrap, socat, ripgrep과 사용자 네임스페이스·seccomp 지원이 필요하다. 먼저 일반 FreeHand에서 로그인한다. Node 경로는 설치할 때 확정하며, 데스크톱 알림 도구는 선택 사항이다.

| 검증 환경 | 확인 범위 |
|---|---|
| Fedora x86-64 호스트 | 설치, 실제 SRT 격리와 체크포인트 복원 |
| Debian Bookworm·Alpine x86-64 (rootless Podman) | 설치·업데이트, 정책·터미널 테스트. 실제 doctor는 컨테이너의 중첩 bind mount 제한으로 중단 |
| x86-64·ARM64 CI | Debian·Alpine 사용자 공간에서 설치 및 회귀 검사. 각 호스트의 커널 격리는 로컬 doctor로 확인 |

배포판 이름이나 CPU 이름으로 실행을 차단하지 않는다. SRT 0.0.83은 x86-64와 ARM64용 seccomp 도구를 포함한다. 새로운 환경에서는 아래 doctor가 두 검사를 모두 통과하는지 확인한다.

이 저장소의 루트에서 실행한다.

```bash
./install.sh
source ~/.bashrc.d/freehand-srt.bash
```

작업할 Git 저장소 루트에서 실행한다.

```bash
srt freehand doctor
srt freehand
```

Bash 시작 설정이 `~/.bashrc.d/*`를 읽으면 새 탭부터 적용된다. 해당 구성이 없는 Bash에서는 `source "$HOME/.bashrc.d/freehand-srt.bash"`를 `~/.bashrc`에 한 번 추가한다. 다른 셸에서는 `~/.local/bin/freehand-srt --review MODEL`로 직접 실행할 수 있다. `srt freehand`는 리뷰어로 `gpt-6.2-sol`을 사용한다. 다른 모델은 `srt freehand --review MODEL`, 규칙만 쓰려면 `freehand-srt`로 실행한다. 다른 프로그램과 SRT 옵션은 원래 실행 파일로 전달한다.

## GNOME Wayland에서 클립보드 이미지 붙여넣기

호스트의 GNOME 터미널에서 `srt freehand`를 시작하고, 이미지를 복사한 뒤 **입력창에서 원래 FreeHand 키 `Ctrl+V`**를 누른다. `[Image #1]`처럼 표시된 뒤 Enter를 눌러야 전송된다. 별도 파일, 새 핫키, GNOME 전역 키 재설정이 필요 없다. 일반 텍스트는 계속 터미널의 붙여넣기(보통 `Ctrl+Shift+V`)를 쓴다. 터미널/데스크톱이 키를 가로채 아예 전달하지 않는 경우 그 키 입력을 TUI에서 감지할 수는 없다.

- 호스트에 `wl-clipboard`의 `wl-paste`가 필요하다. 클립보드에 PNG로 제공된 이미지 한 장을 최대 4,000,000바이트까지, 해당 FreeHand 세션의 이미지 한도 이내에서 받는다. 파일 복사(URL/경로만 제공)와 이미지 내용 복사는 다르다. 실패하면 입력창에 안내하고 텍스트 클립보드를 대신 읽지 않는다. 큰 이미지 등은 파일로 끌어놓을 수 있다(FreeHand 자체 한도 적용).
- 바깥 터미널의 `Ctrl+V`와 안쪽 FreeHand 이미지 입력 콜백이 모두 있어야 일회성 읽기가 진행된다. 브래킷 붙여넣기 안의 제어문자, 모델 출력, 샌드박스 명령 자체는 읽기 권한을 만들지 않는다. PNG는 별도 파이프로 처리해 임시 파일·클립보드 로그를 만들지 않는다. 전송한 이미지는 일반 이미지 첨부처럼 세션/모델에 전달된다. `WAYLAND_DISPLAY`나 세션 버스를 샌드박스에 열지 않는다.
- SSH, tmux/screen, 헤드리스 세션에서는 다른 기기의 붙여넣기 요청으로 PC의 클립보드를 읽지 않는다. Pi 모드와 doctor는 그대로다. SRT 안의 로그 드래그와 `/copy`는 허용되지 않는 데스크톱 쓰기를 시도하지 않고 터미널 자체 복사를 안내한다.
- 다시 설치(`./install.sh`)한 뒤 **새 `srt freehand` 프로세스**부터 적용된다. 이전 대화는 같은 프로젝트에서 `--resume SESSION_ID`로 재개할 수 있다.

## Pi에서 사용하기

Pi 연동은 npm 배포본 1.7.0으로 검증했다. Node에 `--use-env-proxy`와 `--disable-sigusr1` 지원이 필요하다(검증 버전 22.23.1). Linux C 컴파일러와 개발 헤더를 준비한 뒤 설치한다.

```bash
npm install --global --prefix "$HOME/.local" @earendil-works/pi-coding-agent@1.7.0
./install.sh
source ~/.bashrc.d/freehand-srt.bash
```

작업할 Git 저장소에서 `srt pi`를 실행한다. Pi의 기본 모델과 리뷰어는 `gpt-6.2-sol`이다. 둘 다 호스트의 FreeHand ChatGPT 로그인 또는 `FH_REVIEW_API_KEY`를 사용한다. Pi 프로필에는 인증 파일을 복사하지 않는다. 실행 중 로그인 토큰이 만료되면 호스트에서 FreeHand 로그인을 갱신한 뒤 Pi를 다시 시작한다.

Pi 모델이 공개 문서를 읽을 때는 `srt_read` 도구를 사용한다. 예를 들어 “srt_read로 example.org의 페이지 제목을 확인해 줘”라고 입력하면 모델이 선택한 목적지를 공통 리뷰어가 심사한다. 심사로 얻은 권한은 그 GET 한 번에만 유효하다. 사용자가 URL을 브래킷 붙여넣기하면 아래의 세션 단위 규칙이 적용된다.

대화는 `~/.local/state/srt-auto/pi/sessions/` 아래 프로젝트별로 저장된다. `srt pi --continue`로 마지막 대화를 열거나 `srt pi --resume`으로 고른다. 호스트에서 `pi install`로 개인 프로필에 설치한 패키지의 확장과 `~/.pi/agent/extensions`의 개인 확장은 다음 `srt pi` 실행부터 함께 로드된다. 개인 설정의 활성화 필터와 `PI_CODING_AGENT_DIR`도 적용된다. 설치·업데이트는 일반 Pi에서 한다. 프로젝트가 제공하는 확장은 자동으로 불러오지 않으며 작업 폴더나 임시 폴더의 코드를 개인 확장으로 연결하면 실행을 중단한다. MCP 및 세션 포크는 별도로 제한한다.

개인 확장은 샌드박스 안에서 Pi와 같은 프로세스로 실행된다. 확장과 그 의존성은 대화·도구·모델 요청을 다룰 수 있으므로 신뢰하는 소스만 설치한다. 확장이 직접 실행하는 명령과 네트워크 요청에는 기존 SRT 규칙이 적용된다. 자동 심사로 한 번의 익명 조회를 하려면 모델이 `srt_read`를 사용한다. Pi의 기본 OpenAI 인증 인터페이스는 세션 전용 대체값을 제공한다. 기본 fetch 전송 경로가 공식 OpenAI API에 보낼 때만 실제 인증을 붙인다. 자체 HTTP 클라이언트를 쓰는 확장이나 다른 자격증명이 필요한 확장은 추가 연동이 필요할 수 있다.

## 대화 재개와 실행 취소

`/resume`에서 같은 프로젝트의 대화를 고르면 대화 기록이 열리고, 이전 샌드박스의 임시 허용·거절 목록과 리뷰 권한은 만료된다. 호스트는 현재 실행의 키로 인증된 세션 ID와 전환 종료 코드를 함께 확인하고, 기존 프록시와 자식 프로세스를 정리한 뒤 새 샌드박스에서 FreeHand를 재개한다. 다른 프로젝트의 대화는 그 프로젝트에서 시작한다. 세션 ID를 알고 있으면 `srt freehand --resume SESSION_ID`도 가능하다.

`/undo`의 체크포인트용 Git은 호스트 Git 설정을 열지 않고 작동한다. 프로젝트 안에 `/dev/null` 장치로 가려진 파일이 있으면 중첩 경로(예: `.claude/agents`)까지 스냅샷에서 제외한다. 같은 폴더의 일반 파일은 계속 추적한다. 과거 체크포인트를 복원할 때 마스크나 그 상·하위 경로를 건드려야 하면 파일을 바꾸기 전에 중단한다. `doctor`는 최종 샌드박스 안에서 인증 저장소 차단과 임시 파일의 체크포인트·복원을 검사한다.

## FreeHand에서 푸시 한 건 승인하기

**상태줄에 대상이 보이면 `좋아 이제 커밋 푸시하자` 한 번이면 된다.** 시작·재개 시 현재 저장소와 바로 아래 일반 저장소 중 `origin`의 같은 브랜치보다 앞선 곳이 하나면 TUI가 저장소·브랜치·전체 SHA를 먼저 표시한다(로컬 추적 ref 기준, fetch 없음). 이 표시는 권한이 아니다. 사람이 직접 `푸시하자`라고 하면 대상을 재검증하고 그 커밋 한 건만 전송한다. 중간에 “되었나?” 같은 질문을 해도 상태줄의 대상은 유지되지만 단순 동의 문구는 효력을 잃는다. `커밋 푸시하자`는 이미 만든 커밋을 뜻한다. 미커밋 변경이 있으면 임의로 커밋하거나 제외하지 않고 멈춘다.

- 대상이 없거나 모호하면 추측하지 않는다. **`/push now srt-auto`**는 사람이 하위 저장소를 지정하면서 그 저장소의 현재 HEAD 전송을 지시하는 한 줄이다(현재 저장소는 `/push now .`). 부정·질문·인용·여러 줄·작업 중 입력·모델 도구 호출로는 실행하지 않는다. `/push cancel`은 표시된 대상도 지운다.
- `fh-propose-push [상대경로]`(모델)와 `/push [상대경로]`(사람)는 **표시만** 한다. 명시적 제안의 바로 다음 답변으로는 2분 안에 `푸시 허용`도 쓸 수 있다. 2분은 단순 동의 답변의 유효 시간이지, 화면에 표시된 대상을 향한 새 실행 지시의 제한 시간이 아니다. 원격·브랜치·SHA가 바뀌면 종전 지시로 전송하지 않고 변경된 대상을 표시한다. 세션 재개는 새로운 로컬 상태 표시부터 시작하며 과거 승인을 복원하지 않는다.

- GitHub 인증이 필요한 경우 **한 세션·한 저장소에 한 번** `/push login [상대저장소경로]`의 가려진 입력창에서 해당 저장소 전용 쓰기 권한을 설정할 수 있다. **채팅이나 도구에 토큰을 넣지 않는다.** 빈 값으로 지울 수 있고 세션 재개 시에도 사라진다. 호스트 Git 로그인·키체인을 읽지 않는다. 인증은 작업 승인이 아니며, 인증 누락/거절 시 자동 재시도하지 않는다.
- 보호된 TUI가 서명한 승인만 호스트 실행기의 전송 전용 권한을 받는다. 강제 차단·사용자 거부·사설 주소 차단은 유지한다. 일반 셸의 `git push`·`curl`은 새 권한을 받지 않는다. 권한은 작업 종료 시 회수하고, 비정상 종료에 대비한 만료 시간은 90초다. 공개문서 리뷰 모델에는 푸시 요청·토큰을 보내지 않는다.
- 전송 경로: 해당 저장소의 Git receive-pack 광고 GET 1건 → 필요한 경우 같은 저장소에 POST 1건. 원격의 기존 커밋이 조상인지 Git으로 검사하고, 원격에서 확인한 이전 SHA를 갱신 조건으로 보낸다. 정확히 그 브랜치의 성공 응답이 있어야 갱신 성공으로 표시한다. 리디렉션·강제 푸시·태그·복수 목적지·특수 훅·변형된 전송 설정·32 MiB 초과 pack은 지원하지 않는다. 원래 저장소의 `origin/main` 등 추적 ref는 변경하지 않는다. 이 경로는 **리뷰 모드의 FreeHand** 전용이다.

## 네트워크 권한

- 터미널의 브래킷 붙여넣기로 들어온 URL은 정확한 호스트와 포트를 현재 실행 동안 허용한다. **전송 전에 링크를 지워도 허용은 유지된다.** 허용한 호스트에서는 읽기와 게시가 모두 가능하다. 다른 포트와 하위 도메인은 별도 목적지다.
- 리뷰 모드에서 `fh-read https://host/path`, `curl https://host/path`, `curl -fsS https://host/path` 단독 호출은 익명 HTTPS 조회로 실행한다. 미등록 공개 호스트의 경우 최근 직접 입력한 사용자 메시지와 정확한 명령, 호스트·포트를 OpenAI Responses에 보내며 계정 사용량이 발생한다. 리뷰어에는 도구가 없고 요청은 `store:false`다. 사용자가 직접 입력한 내용에는 민감한 정보가 포함될 수 있다. 인증은 FreeHand 로그인 또는 호스트의 `FH_REVIEW_API_KEY`를 사용한다.
- 자동 허용은 해당 조회 한 건에만 적용한다. 리디렉션, 쿼리, 업로드, 사용자 지정 헤더는 이 조회 경로에서 지원하지 않는다. 패키지 설치·복합 셸·직접 입력한 `!` 명령은 일반 SRT 정책을 따른다. 사설·로컬 목적지와 IP 리터럴에는 자동 권한을 주지 않는다.
- 리뷰어 장애나 불확실한 판단은 사람에게 넘긴다. 일반 미등록 목적지는 서로 다른 목적지가 연속 세 번 거절될 때 알린다. 호스트 터미널에서 `freehand-srt pending RUN`, `freehand-srt allow RUN host:443`, `freehand-srt deny RUN host:443`를 사용한다. RUN은 시작할 때 출력되는 실행 ID다. `freehand-srt stats RUN`은 심사 횟수·승인율·알림 횟수를 보여준다.
- 규칙상 모델·인증 호스트는 심사를 생략한다. FreeHand와 그 자식 도구는 프로젝트와 FreeHand 상태 저장소를 공유한다. 허용된 네트워크를 통한 정보 전송까지 막아 주는 구성은 아니다. 인증 저장소 마스킹의 실제 범위는 [파일 정책](src/config.mjs)에서 확인할 수 있다.

## 무엇이 어디에 있는가

| 위치 | 역할 |
|---|---|
| `src/` | 호스트 실행기, 샌드박스 안의 FreeHand 연동 코드, Bash 진입점, 기본 정책과 모델 안내문 |
| `test/` | 네트워크 정책, 터미널, 대화 전환, 체크포인트 회귀 검사 |
| `~/.local/lib/freehand-srt/` | 설치된 릴리스와 현재 릴리스를 선택하는 `current` 링크 |
| `~/.local/bin/freehand-srt`, `~/.bashrc.d/freehand-srt.bash` | 현재 릴리스의 진입점을 가리키는 링크 |
| `~/.freehand/` | 기존 대화, 인증, 체크포인트 |
| `$XDG_RUNTIME_DIR/freehand-srt/run-*/` | 실행 중에만 쓰는 승인 소켓, 최근 거절 사유, 감사 기록. XDG 경로와 /run/user/UID가 모두 없으면 ~/.local/state/srt-auto/runtime 사용 |

업데이트도 `./install.sh` 한 번이다. 내용이 같으면 설치본을 재사용하고 버전이 달라지면 `current`를 원자적으로 전환한다. 실행 중인 대화는 시작 당시 버전을 계속 사용한다. 기존 사용자 파일과 관리 대상이 충돌하면 설치를 중단한다.

`~/.srt-settings.json`이 있으면 그 정책을 검증해서 적용하고, 없으면 [동봉한 기본 정책](src/default-settings.json)을 사용한다. 선택적으로 `~/.config/freehand-srt/trusted.json`에 정확한 목적지 목록(예: `["docs.example.org:443"]`)을 지정할 수 있다. [FreeHand용 네트워크 안내](src/agent-guide.md)는 새 대화의 첫 컨텍스트에 포함된다.

## 검증

저장소 루트에서 실행한다.

```bash
node --test test/*.test.mjs
python3 -I -B test/test_push.py
python3 -I -B test/test_pty.py
python3 -I -B test/test_image_input.py
"$(dirname "$(readlink -f "$(type -P freehand)")")/python" -I -B test/test_undo.py
```

설치 후 실제 동작은 Git 저장소에서 `srt freehand doctor`로 검사한다. 대화 전환은 TUI에서 `/resume`으로 이전 대화를 선택하고 기록과 입력창이 다시 표시되는지 확인한다.
