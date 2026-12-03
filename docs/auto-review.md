# Auto-Review: 한 번 읽을 권한과 호스트를 열 권한은 다르다

> 현재 FreeHand는 순정 샌드박스 실행만 사용하며 오토리뷰·전용 어댑터는 보류했다. 아래 FreeHand 연동 설명은 과거 설계 기록이다. Pi의 공통 심사 코드는 유지한다. 현재 사용법은 [README](../README.md)를 따른다.

**결정:** Codex의 심사기를 포팅하지 않는다. 가져오는 것은 *승인의 단위를 실제 실행 권한에 맞춘다*는 원칙이다. 이 프로젝트는 일반 셸이 안전한지 판정하지 않고 공개 문서 GET 한 건만 중개한다.

| 누가 결정하는가 | 알고 있는 것 | 집행 경계 |
|---|---|---|
| Codex CLI `rust-v0.173.0` | 도구 호출, 요청 권한, 실행 컨텍스트 | 도구 오케스트레이터가 샌드박스와 승인 흐름을 함께 제어한다. 검토된 권한으로 부족해 승격 재시도가 필요하면 새 판단이 필요하다. 결정 부재는 자동 허용이 아니다. |
| Anthropic SRT `0.0.83` | 일반 네트워크 콜백은 `host, port` | 파일 격리·프록시·실제 연결 주소를 집행한다. 일반 CONNECT에 URL 경로·메서드·사용자 의도는 없다. 정적 거절 → 정적 허용 → 엄격 목록의 미일치 거절 → 명령별 목록 → 콜백 순서다. |
| `srt-auto` | 보호된 입력과 도구가 제안한 작업 | 셸 문자열을 실행하지 않는다. **클라이언트**가 URL·메서드·헤더·리디렉션을 제한하고 **SRT**는 그 클라이언트의 단기 표식에 호스트·포트를 열어 준다. 일반 셸에는 표식을 전달하지 않는다. |

## 유지할 계약

1. **정책이 먼저다.** 구성의 `strictAllowlist`를 완화하지 않는다. 도메인·주소의 사전 점검은 모델에 불필요한 자료를 보내지 않기 위한 것이지 실제 연결 검사 대체물이 아니다. 정책 위반은 직접 사용자 지시로도 풀지 않는다.
2. **제안은 권한이 아니다.** `review-actions.mjs`가 허용하는 작업 모양을 정한다. `review-provider.mjs`는 그 작업과 제한된 사용자 입력을 받아 `allow/deny/ask`만 돌려준다. 모델에는 관리자·권한표·셸을 주지 않는다. 판단을 캐시하지 않고 모호하거나 오류면 연결하지 않는다.
3. **판단은 세션 권한이 아니다.** `review.mjs`가 서명·순서·취소·범위를 확인하고, 승인 시 명령별 권한만 등록한다. 정상 종료·시간 만료·운영자 거부에서 회수한다. 호스트 전체 허용은 별도 `Policy.human` 또는 명시적으로 구성한 신뢰 목록의 일이다. 일반 CONNECT를 마지막 셸 명령과 시간상 매칭하지 않는다.
4. **읽기와 쓰기를 분리한다.** 푸시에는 모델 판단을 사용하지 않는다. 기존 보호된 전송기가 사람이 지정한 저장소·브랜치·커밋만 보낸다. 입력 처리기 하나가 푸시 지시를 먼저 소비하므로 그 입력이 다시 읽기 심사 증거가 되지 않는다. 클립보드 이미지는 기존 제스처 경로로만 읽는다.

## 다음 업데이트에서 확인할 것

- SRT/Pi의 배포 버전은 `src/upstream-versions.json` 한 곳을 실행기·CI가 읽는다. 실제 SRT 패키지로 `test/guard.test.mjs`와 전체 회귀를 실행한다. 사전 점검에 쓰는 비공개 SRT 도메인 매처와 DNS 가드는 `src/srt-network.mjs` 한 곳에 둔다. 공개 API가 생기면 이 경계만 교체한다. 비공개 의존성이 없어진 것은 아니다.
- FreeHand는 기존 `freehand-compat.json` 계약을 유지한다. 검토하지 않은 버전은 모델 심사·푸시 없이 순정 CLI를 SRT 안에서 실행한다. 검토한 버전에서만 TUI/도구 어댑터를 켠다. Pi의 개인 확장은 신뢰한 코드라는 기존 전제를 바꾸지 않는다.
- 통과 기준은 실제 동작이다: 동일 URL 재호출에도 새 판단, 다른 URL·메서드로 재사용 불가, 거절·취소 뒤 호스트 권한 없음, 일반 셸로 권한 전파 없음. 인증 실패는 승인 실패와 구분한다. 로컬 회귀 통과는 라이브 모델 응답이나 모든 플랫폼의 격리 검증을 대신하지 않는다.

**비교한 소스:** Codex [도구 오케스트레이터](https://github.com/openai/codex/blob/fcff6f6317b59220fa4a928b10c8f75cc706960d/codex-rs/core/src/tools/orchestrator.rs), [Guardian 결정](https://github.com/openai/codex/blob/fcff6f6317b59220fa4a928b10c8f75cc706960d/codex-rs/core/src/guardian/decision.rs), [샌드박스 관리자](https://github.com/openai/codex/blob/fcff6f6317b59220fa4a928b10c8f75cc706960d/codex-rs/sandboxing/src/manager.rs). SRT는 설치한 npm `@anthropic-ai/sandbox-runtime@0.0.83`의 `dist/index.d.ts`, `dist/sandbox/sandbox-schemas.d.ts`, `dist/sandbox/sandbox-manager.js` (`filterNetworkRequest`) 기준이다. 릴리스와 개발 브랜치를 같은 버전으로 간주하지 않는다.
