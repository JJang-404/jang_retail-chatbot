# W0-03 Claude Code CLI 설치·실행 경로 (FMC)

| 항목 | 내용 |
|---|---|
| 문서 ID | W0-03 |
| 주차·단계 | 0주차 · 사전 준비 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 과제 원문 [0주차_사전준비_환경점검_프롬프트.md](../../../실습자료/0주차_사전준비_환경점검_프롬프트.md) W0-03 · 리테일 0주차 결과 [W0-03_ClaudeCodeCLI설치.md](../../../실습산출물/0주차/W0-03_ClaudeCodeCLI설치.md) · 오늘 재실측 [`W0-11_doctor_2611271632.log`](W0-11_doctor_2611271632.log) |
| 상태 | 검증 |

> FMC는 리테일 실습과 **같은 맥·같은 k3d·같은 Ollama**를 쓴다. 그래서 설치·설정은 다시 하지 않고(리테일 0주차에서 끝남, 링크), 오늘 다시 재서 FMC 기준으로 판정한다(J-5·J-6).

## 과제 요구 → 위치

| 과제 [요청] | 위치 |
|---|---|
| CLI 설치·PATH·셸별 검증 | 리테일 [W0-03_ClaudeCodeCLI설치.md](../../../실습산출물/0주차/W0-03_ClaudeCodeCLI설치.md), [`scripts/verify-claude-cli.sh`](../../../실습산출물/0주차/scripts/verify-claude-cli.sh) |

## 오늘 다시 잰 값

| 항목 | 결과 |
|---|---|
| 세 셸(zsh·bash·sh) 같은 경로·버전 | **PASS** — PASS (세 셸 모두 네이티브 claude, 버전 2.1.332 (Claude Code)) |

FMC 작업은 같은 CLI(또는 데스크톱 앱 Code 탭)로 한다. 하네스는 저장소 루트 `CLAUDE.md`(R-1~R-11, 브랜치 규칙 B-1~B-8)와 [`../../CLAUDE.md`](../../CLAUDE.md)(J-1~J-6)다.
