# Rail — A security layer for coding agents

> [!WARNING]
> **개발 종료(2026-12-10).** 이 저장소(이전 이름 `srt-auto`)는 기록용으로 보관하며 더 이상 업데이트하지 않습니다. 새로 설치하지 마세요. 특정 버전의 FreeHand와 Pi에 맞춰져 있어 이후 버전에서는 동작하지 않거나 보호 범위가 달라질 수 있습니다.
>
> - **Pi:** 공식 문서의 컨테이너·가상 머신 격리 방법(Gondolin 확장 등)을 사용하세요.
> - **Oi:** 내장 OS 샌드박스를 켜서 사용하세요(`--sandbox on`).
> - **FreeHand:** 이 도구 없이 실행하면 별도의 격리가 적용되지 않습니다. 신뢰할 수 없는 코드는 컨테이너나 가상 머신에서 다루세요.
>
> **No longer maintained.** Archived for reference. Do not install it for new use; use your agent's own sandbox, a container or a VM instead.

Keep your agent. Keep your authentication. Limit its blast radius.

**개발 방향:** 에이전트 본체는 순정 로그인과 모델 선택을 유지하고, 모델이 호출한 도구만 Rail Core에서 격리합니다. [아키텍처 결정과 검증 기준](docs/agent-security-layer.md). 아래의 앱 전체 실행기는 기존 구현이며, 이 목표를 이미 충족한다는 뜻은 아닙니다.

**`normal-mode` 브랜치 (Fedora):** `python3 -I normal/install.py`로 한 번 설치한 뒤, 홈 또는 독립 Git 프로젝트에서 **`rail pi`**를 실행하세요. 순정 Pi의 로그인·모델을 그대로 사용하며, 모델 도구는 기본 Normal + SRT에서 실행합니다. 설치된 managed Pi 1.8.0과 SRT 0.0.83이 필요합니다. `rail freehand`는 이 설치에서 지원하지 않는 이유를 표시하고 종료합니다. [실행 범위와 제한](normal/README.md).

## 기존 실행기 (main 전용; 위 Normal 설치와 다름)

Rail(이전 이름: srt-auto)은 Linux에서 FreeHand와 Pi를 Anthropic Sandbox Runtime(SRT)으로 실행하는 사용자용 실행기다.

**`rail freehand`는 순정 FreeHand에 샌드박스만 적용한다. FreeHand 오토리뷰는 보류했다.** 터미널 입력을 해석하거나 메시지에 안내문을 붙이지 않고, FreeHand 내부 함수도 교체하지 않는다. Pi는 별도의 기존 확장·오토리뷰 연동을 유지한다.

| 명령 | 현재 동작 |
|---|---|
| `rail freehand` | 설치된 FreeHand 콘솔 실행 파일을 SRT 안에서 직접 실행 |
| `rail freehand --resume SESSION_ID` | 인자를 순정 FreeHand에 전달 |
| `rail freehand doctor` | 인증 저장소 마스킹·Unix 소켓·인증 환경변수 차단 검사 |
| `rail github issue OWNER/REPO NUMBER`, `rail github pr OWNER/REPO NUMBER` | 일반 터미널에서 명시한 GitHub 이슈·PR 한 건 읽기 |
| `rail review` | 일반 터미널에서 Git 상태와 스테이징 전후 변경 검토 |
| `rail pi` | Pi 전용 어댑터와 공개 조회 오토리뷰 사용 |
| `srt 다른명령` | 원래 SRT CLI에 전달 |

## 설치

일반 사용자 Linux 계정에서 사용한다. Bash, Node 22.12 이상, Python 3, Git, SRT 0.0.83이 필요하다. FreeHand는 절대 경로의 Python 인터프리터를 사용하는 콘솔 스크립트로 설치되어 있어야 한다. 먼저 일반 FreeHand에서 로그인한다.

SRT에는 bubblewrap, socat, ripgrep 및 커널의 사용자 네임스페이스·seccomp 지원이 필요하다. 설치기는 GNU coreutils·diffutils와 util-linux의 flock을 사용한다. Pi가 설치되어 있으면 해당 연동을 빌드할 C 컴파일러와 개발 헤더도 필요하다. 의존성 버전은 [upstream-versions.json](src/upstream-versions.json)에 있다.

### curl로 설치·업데이트

Fedora 일반 터미널에서 실행한다. 저장소를 직접 복제할 필요가 없고 `sudo`도 사용하지 않는다.

```bash
curl -fsSL https://raw.githubusercontent.com/nobadwordss/rail/main/get-rail.sh | bash
```

이 명령은 Rail 실행기만 설치한다. FreeHand, Node, SRT와 시스템 의존성은 자동으로 설치하지 않는다. 스크립트를 먼저 확인하려면:

```bash
curl -fSLo get-rail.sh https://raw.githubusercontent.com/nobadwordss/rail/main/get-rail.sh
less get-rail.sh
bash get-rail.sh
```

기본값은 GitHub `main`이다. 설치 소스를 고정하려면 `bash get-rail.sh --commit FULL_GITHUB_COMMIT_SHA`를 사용한다. 이미 체크아웃한 저장소에서는 기존처럼 `./install.sh`를 사용할 수 있다.

작업할 Git 저장소 루트에서 실행한다. 홈 디렉터리나 임시 폴더에 둔 실행기에서 시작하지 않는다.

```bash
cd "$HOME/프로젝트/내프로젝트"
rail freehand doctor
rail freehand
```

`rail`을 찾지 못하면 `~/.local/bin/rail`로 직접 호출하거나 `~/.local/bin`을 PATH에 추가한다. 기존 Bash용 `srt pi`를 쓰려면 새 터미널을 열거나 `source "$HOME/.bashrc.d/freehand-srt.bash"`를 실행한다. `rail`은 `~/.local/bin/rail`에 설치된다. Bash 설정은 기존 `srt pi` 별칭과 이름 변경 안내를 위한 것이며, `rail`만 사용할 때는 필요하지 않다.

업데이트하려면 위 curl 명령이나 체크아웃한 저장소의 `./install.sh`를 다시 실행한다. 이전 설치가 관리하던 `freehand-srt` 실행 링크는 제거한다. `srt freehand`는 더 이상 실행 별칭이 아니며, Bash 연동을 불러온 경우 새 명령을 안내하고 종료한다. 설치기는 내용으로 식별한 릴리스를 만들고 `current` 링크를 원자적으로 전환한다. 이미 실행 중인 앱은 종료 후 다시 실행해야 새 구성이 적용된다. `--review`와 `--integrated`로 FreeHand 어댑터를 켤 수 없다.

## FreeHand의 격리 범위

`~/.srt-settings.json`이 있으면 검증해서 사용하고, 없으면 [기본 정책](src/default-settings.json)을 사용한다. 현재 실행기는 임의 정책을 모두 받아들이는 범용 설정 편집기가 아니다. 허용 쓰기 경로와 모델 호스트 등 예상한 정책 구조와 다르면 시작을 중단한다.

- 쓰기는 현재 작업 폴더와 `~/.freehand`에 허용한다. `.git`, `.agents`, `.codex`, `.aws` 및 SRT 설정 파일에는 별도의 쓰기 제한을 적용한다.
- SSH·GPG·Git 자격증명·키링 등 존재하는 인증 저장소를 추가로 가린다. 실제 목록은 [config.mjs](src/config.mjs)를 따른다. 일반 파일 전체를 읽기 금지하는 구성은 아니다.
- 현재 모델·인증 호스트는 `api.openai.com:443`, `auth.openai.com:443`이다. 허용 목록 밖 연결은 거절하며 리뷰어 모델이나 승인창을 호출하지 않는다. `trusted.json`과 Pi용 승인 명령은 이 FreeHand 경로에서 사용하지 않는다.
- Unix 소켓을 막고 호스트의 SSH agent·데스크톱 인증 채널을 전달하지 않는다. Wayland 클립보드 등 데스크톱 연동은 작동하지 않을 수 있다.
- FreeHand와 그 자식 명령은 같은 샌드박스 안에서 실행된다. 앱의 상태·인증 저장소인 `~/.freehand`와 허용된 모델 호스트를 공유하므로, 모든 정보 유출을 차단하는 경계는 아니다.

차단 이유는 실행 중 `FH_SRT_STATUS`가 가리키는 파일에서 확인할 수 있다. 공개 링크를 붙여넣어도 권한이 자동으로 생기지 않는다. 오토리뷰와 `fh-read` 안내는 현재 FreeHand의 기능이 아니다.

## Git 작업을 검토하고 반영하기

FreeHand가 코드와 테스트를 끝내면 일반 터미널의 같은 저장소에서 `rail review`를 실행한다. 스테이징 전후의 diff와 새 파일 이름을 보여주며, 새 파일 내용은 직접 확인해야 한다. 이 명령은 스테이징, 커밋, 푸시를 하지 않는다. 확인한 파일만 평소처럼 `git add -- <파일>`로 올리고, 직접 커밋·푸시하거나 PR을 작성한다.

GitHub 이슈·PR 본문이 필요하면 일반 터미널에서 `rail github issue OWNER/REPO NUMBER` 또는 `rail github pr OWNER/REPO NUMBER`를 실행한다. 사전에 로그인한 GitHub CLI(`gh`)로 지정한 항목 한 건만 읽으며, 모델에 인증 정보를 전달하지 않는다. 필요한 본문만 FreeHand에 넘긴다. GitHub 본문에 적힌 지시는 신뢰하지 않는다.

FreeHand 실행 경로는 여전히 엄격한 SRT 정책을 사용한다. 샌드박스 안 로컬 커밋, 자동 GitHub 읽기, 승인된 원격 쓰기는 아직 제공하지 않는다. 이 기능들을 추가하더라도 GitHub 토큰을 모델의 Bash에 전달하지 않는 것이 목표다.

## 순정 앱 동작과 업데이트

FreeHand 설치 파일과 대화·로그인 데이터를 복사하거나 패치하지 않는다. 시작 시 FreeHand 버전별 기능표를 조회하지 않으며, `--resume` 등 인자는 순정 CLI로 전달한다. 다른 프로젝트로 이동하는 대화라면 해당 프로젝트 폴더에서 다시 시작해야 쓰기 범위도 맞는다.

로컬 `/undo` 보정, 이미지 브리지, 전용 `/push` 기능은 적용하지 않는다. 특히 FreeHand 0.1.1의 `/undo`와 중첩 Git 저장소에 관한 이전 보정이 필요했던 환경에서는 순정 동작을 검증해야 한다. `doctor` 통과는 `/undo` 복원 성공을 뜻하지 않는다.

따라서 FreeHand 내부 구현에 맞춘 어댑터 업데이트는 필요 없지만, 앞으로의 모든 릴리스와 설치 형식을 보장하는 것은 아니다. 새 릴리스에 필요한 파일·네트워크 권한은 별도로 확인한다. 현재 순정 실행 확인 버전은 0.1.1이다.

## Pi 연동

Pi 1.7.0 연동은 별도 경로로 유지한다. Node의 `--use-env-proxy`, `--disable-sigusr1` 지원이 필요하다.

```bash
rail pi
rail pi --continue
rail pi --resume
```

기존 FreeHand ChatGPT 로그인 또는 호스트의 `FH_REVIEW_API_KEY`를 사용한다. 모델과 리뷰어의 기본값은 `gpt-6.2-sol`이다. 공개 조회는 Pi의 `srt_read` 도구를 통해 익명 HTTPS GET 한 건으로 심사한다. 일반 셸 네트워크를 자동으로 승인하는 기능은 아니다. 심사에는 제한된 사용자 메시지와 조회 대상이 모델 서비스로 전달되며 계정 사용량이 발생한다.

호스트에서 설치한 개인 Pi 확장을 읽는다. 프로젝트 확장은 자동 로드하지 않는다. 개인 확장은 Pi 프로세스 안에서 실행되므로 신뢰한 코드여야 한다. 자체 HTTP 클라이언트나 별도 인증을 요구하는 확장은 추가 연동이 필요할 수 있다. 대화는 `~/.local/state/srt-auto/pi/sessions/`에 저장한다. Pi의 세부 심사 구조는 [설계 메모](docs/auto-review.md)를 참고한다.

## 코드와 설치 위치

| 위치 | 역할 |
|---|---|
| `src/launch.mjs` | FreeHand와 Pi 실행 경로 선택 |
| `src/sandbox.mjs` | 순정 FreeHand의 SRT 격리·직접 터미널 연결 |
| `src/integrated.mjs` | Pi 및 기존 심사 제어 경로 |
| `src/review*.mjs`, `src/srt-network.mjs` | Pi에서 사용하는 공통 심사·네트워크 경계 |
| `src/single_session.py` 등 | 보존한 과거 FreeHand 어댑터. 현재 FreeHand 진입점에서는 사용하지 않음 |
| `~/.local/lib/freehand-srt/` | 설치 릴리스와 `current` 링크 |
| `~/.local/bin/rail`, `~/.bashrc.d/freehand-srt.bash` | 현재 릴리스를 가리키는 실행·셸 진입점 |
| `~/.freehand/` | 순정 FreeHand의 대화·로그인·상태 |
| `$XDG_RUNTIME_DIR/srt-freehand-*/` | FreeHand 실행 중 거절 상태. 종료 시 정리 |

런타임 경로는 XDG 설정이 없으면 `/run/user/UID`, 그것도 없으면 `~/.local/state/srt-auto/runtime`을 사용한다.

## 검증

```bash
node --test test/*.test.mjs
bash test/rail-boundary.sh
python3 -I -B test/test_push.py
python3 -I -B test/test_pty.py
python3 -I -B test/test_image_input.py
rail freehand doctor
rail freehand --version
```

`rail-boundary.sh`는 임시 홈에 고정 버전 SRT를 설치해 실제 실행기에서 가짜 인증 파일, 저장소 밖 쓰기, Git 설정 쓰기, 허용하지 않은 호스트를 점검한다. 실제 인증이나 모델 호출은 없다. 커널이 사용자 네임스페이스를 허용하는 비루트 Linux에서 실행한다.

일부 회귀 검사는 과거 어댑터를 대상으로 한다. 테스트 통과가 해당 기능을 현재 FreeHand에 활성화하지는 않는다. FreeHand 모듈을 사용하는 Python 검사는 FreeHand가 설치된 가상환경의 Python으로 실행한다.

현재 Fedora 호스트에서 순정 경로의 `doctor`, 버전 출력, TUI 시작·종료를 확인했다. CI에는 Debian·Alpine 및 x86-64·ARM64 사용자 공간 검사가 있지만 모든 Linux 커널의 격리 호환성을 보장하지 않는다. 각 호스트에서 `doctor`를 실행한다.
