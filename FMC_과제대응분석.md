# FMC 과제 대응 분석 — 교수님 1·2주차 프롬프트를 우리 프로젝트로

| 항목 | 내용 |
|---|---|
| 문서 목적 | 교수님 0·1·2주차 실습 프롬프트(0주차 11 + 38개)를 개인 주제 FMC로 바꾼 프롬프트와, 프롬프트마다 **기대 결과물·현재 상태(실측)·남은 일**을 한 표로 본다 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 교수님 원문 `../실습자료/{1,2}주차_실습_프롬프트.md` · FMC 프롬프트 [실습자료/FMC_1주차_실습_프롬프트.md](실습자료/FMC_1주차_실습_프롬프트.md)·[실습자료/FMC_2주차_실습_프롬프트.md](실습자료/FMC_2주차_실습_프롬프트.md) · 정본 `../산출물/sdd/`(FMC) · 디스크 실측(2026-11-27) · 기존 FMC 코드 실제 실행 결과(§2) · 교수님 저장소 최종본 `../강의자료/retail-chatbot/`(커밋 `7a0c651`, 11-21) — 2026-11-28 받은 zip 3개와 대조(§7) |
| 상태 | 검증(상태·실행 결과는 실측, 2026-11-27 2차 갱신: W1-P2-02·W1-P5-01·W2-P1-02~W2-P3-04 · 2026-11-28 3차: 교수님 자료 대조 §7, W1-P3-05 행 추가) · 결정 사항은 **사용자 확인 필요**(§5) |

> 프롬프트 본문은 위 두 파일에만 있다(이 문서에 다시 쓰지 않음). 이 문서는 상태·결과·결정만 모은다.

## 1. 요약

| 구분 | 프롬프트 | 완료 | 부분 | 없음 |
|---|---|---|---|---|
| 0주차 | 11 | 11 | 0 | 0 |
| 1주차 | 20 + 추가 1 | 14 | 3 | 4 |
| 2주차 | 18 | 5 | 6 | 7 |

- 1주차 **추가 1** = W1-P3-05(API·인터페이스·시퀀스 설계서와 코드 대조 검사기). 프롬프트 파일에는 없고 교수님 저장소에만 있는 산출물이다(11-20 작성, 커밋 `b6dd5ca`) — §3 표·§7.
- W1-P3-06(모니터링 재설계)은 FMC에만 있는 추가 작업이라 이 표에 세지 않는다. 진행은 [실습산출물/1주차/00_산출물목록.md](실습산출물/1주차/00_산출물목록.md)의 W1-P3-06 행.

- **0주차(환경)는 끝났다** — 리테일 0주차 설치를 재사용하고 FMC 기준으로 다시 쟀다: [실습산출물/0주차/W0-11_doctor.md](실습산출물/0주차/W0-11_doctor.md) PASS 21·WARN 1·FAIL 0, 부정 시험 FAIL 3(종료 1).
- **설계 문서(P1~P3)는 대부분 있다** — 정본 `산출물/sdd`(요구 FMC-F001~F009·AC 30, 구성요소 FC-01~14, ADR-201~204)와 이번에 만든 과제 형식 보기 6개.
- **실행 코드는 '부품'까지 있다** — 시뮬레이터·트레이서(적재·끊김 판정)·SECS/GEM 실습·FDC 실습·C# 학습판·화면 시제품. 모두 실제로 돌려 통과(§2).
- **아직 없는 것은 '서비스로 묶는 일'** — `fmc-data`(판정 API), FMC 에이전트(진단·NL2SQL·설명), 화면 실연동, 빌드·배포·E2E, 2주차 파이프라인·평가 하네스. 1주차 `app/`에는 명세서 생성기만 있고, 2주차는 P1~P3 설계 문서 9개와 생성기·인덱스 정의만 있다(2026-11-27 갱신).

## 2. 기존 FMC 코드 실제 실행 결과 (2026-11-27)

| 대상 | 명령 | cwd | 종료코드 | 통과/실패 | 소요 | 핵심 결과 |
|---|---|---|---|---|---|---|
| fmc-simulator pytest | uv run pytest -v | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-simulator | 0 | 48/0 | 8s | 48 passed (README 표기 42개는 오래된 수치) |
| fmc-simulator 샘플 생성 | uv run fmc-sim --config config/sample.yaml --out <scratchpad>/sim_out | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-simulator | 0 | - | <1s | trace 6056행·heartbeat 356행·event 88행·이상 8건 (추적 파일 sample/ 덮어쓰기 방지 위해 출력 경로 변경) |
| fmc-simulator 계약 검사 | uv run fmc-validate <scratchpad>/sim_out | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-simulator | 0 | 통과 | 3s | 계약 v0.2 검사 통과: 6501건, collect_id 중복 0 |
| fmc-tracer pytest | uv run pytest -v | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-tracer | 0 | 13/0 (skip 0) | 11s | PG 통합 5개 포함 13 passed (fmc-tracer-pg 사용) |
| fmc-tracer 재생·평가 | uv run fmc-tracer --sim-out ../fmc-simulator/sample --reload-twice | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-tracer | 0 | 정답 4/4 | 4s | 감지 지연 [10,25,25,45]초 · 오탐 주기 0(0.0%) · 알림 11건 · Bronze 6412건(재적재 중복 6412건 무시); drift 등 4건은 범위 밖(FDC) |
| fmc-secsgem-lab pytest (1차) | uv run pytest -q | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-secsgem-lab | 1 | 25/1 | 62s | FAIL test_link_disconnect_and_reconnect: 재접속 뒤 S6F1 없음 (타이밍 의존 추정) |
| fmc-secsgem-lab pytest (재실행) | uv run pytest -q | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-secsgem-lab | 0 | 26/0 | 61s | 26 passed (1차 실패는 재현 안 됨 = 불안정 가능성) |
| fmc-fdc-lab pytest | uv run pytest -q | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-fdc-lab | 0 | 22/0 | 5s | 22 passed |
| fmc-fdc-lab 파이프라인 | uv run fdc-run | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-fdc-lab | 0 | - | 16s | PCA 경보율 홀드아웃 0.031 / 고장 0.81; 특징 186개; results/ 재생성(내용 해시 동일) |
| fmc-walkthrough-cs | dotnet run (SDK 7.0.317) | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/services/fmc-walkthrough-cs | 0 | 19/0 | 1s | 모두 통과 (Python 대조 19항목) |
| 시제품_E 판정 모델 | node --test 점검/ | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물/최종/FMC/시제품_E_모니터링 | 0 | 24/0 | 11s | tests 24 pass 24 fail 0 |
| 시제품_E 전체검증.sh | bash 점검/전체검증.sh | - | - | - | - | 실행 불가(미실행): headless Chrome 화면 검증 69항목·포트 서버 기동 필요, 지시상 서버 기동 금지. L1·L2 해당분은 위에서 개별 실행 |
| 저장소 tests (unittest) | python3 -m unittest discover -s tests -t . | /Users/jang/Desktop/git/매치업 X AI 교육과정 실습/심화 프로젝트/산출물 | 1 | 59/2 | 3s | 실패 2건은 문서 구조 검사(상대링크 깨짐 223건 중 node_modules 등, 표 열 수 18건) — FMC 코드와 무관 |

- 트레이서 재생은 직접 다시 돌려 같은 값 확인: **정답 4/4**(A01~A04 경로 장애), 감지 지연 10·25·25·45초, 오탐 0%, 알림 11건. A05~A08(값 이상 4종)은 '범위 밖(FDC 값 판정)' — F002 값 판정은 아직 코드가 없다.
- secsgem-lab 1차 1건 실패 → 재실행 26/26: 타이밍에 따라 흔들리는 시험으로 보임(원인 미확인).
- `산출물/` 저장소 단위 시험 2건 실패는 문서 구조 검사(깨진 상대 링크 223건 — 대부분 `sdd/99_toolchain/06_deck/node_modules`, 표 열 수 불일치 18건)로 FMC 코드와 무관.
- 화면 시제품 전체 검증(`점검/전체검증.sh`의 화면 69항목)은 서버·브라우저 기동이 필요해 이번에 돌리지 않았다(판정 모델 시험 24/24만 실행).

## 3. 1주차 — 프롬프트별 상태

프롬프트 원문: [실습자료/FMC_1주차_실습_프롬프트.md](실습자료/FMC_1주차_실습_프롬프트.md)

| ID | FMC 제목 | 기대 결과물(경로) | 현재 상태 | 근거 | 남은 일 | 크기 |
|---|---|---|---|---|---|---|
| W1-P1-01 | 업무 조사와 서비스 정의(FMC) | jang_retail-chatbot/실습산출물/1주차/P1_기획/W1-P1-01_업무조사.md, W1-P1-01_서비스정의.md | 완료 | jang_retail-chatbot/실습산출물/1주차/P1_기획/W1-P1-01_검증.md — 경로 22개 누락 0, 정본 복사 0, 출처 URL 8개 200 PASS(본문 대조는 안 함; pdf.com·zenodo 403은 제외) | 없음(정본 제안 P-1~P-4만 사용자 결정 대기) | S |
| W1-P1-02 | 폴더·색인·J규칙 정리(저장소 신규 생성 없음) | jang_retail-chatbot/실습산출물/1주차/00_산출물목록.md, P1_기획/W1-P1-02_검증.md | 완료 | [W1-P1-02_검증.md](실습산출물/1주차/P1_기획/W1-P1-02_검증.md) — 비공개 저장소·`.env` 무시·R 11·J 6·단계 폴더 10/10 PASS(2026-11-27) | 없음 | S |
| W1-P2-01 | 정본 FMC-F001~F009를 FR·NFR·AC 색인으로 연결 | jang_retail-chatbot/실습산출물/1주차/P2_분석/W1-P2-01_요구사항정본.md | 완료 | jang_retail-chatbot/실습산출물/1주차/P2_분석/W1-P2-01_검증.md — F 9개·AC 30개·NFR 8개 일치, 링크, 복사 0, [요청] 10행 모두 PASS | 정본 제안(👍 이벤트 등) 결정; 00_산출물목록 등록 | S |
| W1-P2-02 | FMC 요구사항 명세서 xlsx 생성·--verify | jang_retail-chatbot/실습산출물/1주차/app/tools/gen_requirements_xlsx.py, P2_분석/W1-P2-02_요구사항명세서.xlsx | 완료 | [W1-P2-02_검증.md](실습산출물/1주차/P2_분석/W1-P2-02_검증.md) — `--verify` FR 9·AC 30·NFR 8 정본 일치·공란 0, 음성 시험 2/2 검출(2026-11-27) | MoSCoW 제안값(F001~F007 Must, F008·F009 Should) 사용자 확정 | S |
| W1-P3-01 | FMC 아키텍처 대응표·API 4개 yaml | jang_retail-chatbot/실습산출물/1주차/P3_설계/W1-P3-01_아키텍처설계서.md, api/*.yaml, adr/ | 완료 | [W1-P3-01_검증.md](실습산출물/1주차/P3_설계/W1-P3-01_검증.md) — OpenAPI 4개 redocly lint 오류 0, 검사 13/13(FC 14/14·FR 9/9·링크 107 깨짐 0), ADR-004 제안 | 정본 제안 5건(첫 토큰 3초 위험 포함), Mermaid 렌더 미확인 | M |
| W1-P3-02 | 데이터 설계(bronze·ops·chat·ES/Qdrant, 그래프 없음) | jang_retail-chatbot/실습산출물/1주차/P3_설계/W1-P3-02_데이터설계서.md, app/platform/data/*, app/data/seed/* | 완료 | [W1-P3-02_검증.md](실습산출물/1주차/P3_설계/W1-P3-02_검증.md) — 임시 PG 18.7에 V1·grant 적용, 샘플 6,056행 적재·경로 이상 4/4, `fmc_ro` 쓰기 거부, ES·Qdrant 27청크 검색 PASS | G-2 bronze.event·G-6 ops.value_alert 승인, 2주차 필드 이름 맞춤, 근거 임계 0.6 재측정 | M |
| W1-P3-03 | 시제품 E 이식 Vue 목업·캡처·화면설계서 | jang_retail-chatbot/실습산출물/1주차/app/services/fmc-web, P3_설계/screens/SCR-0n.png, 화면설계서.pptx | 완료 | [W1-P3-03_검증.md](실습산출물/1주차/P3_설계/W1-P3-03_검증.md) — fmc-web 목업 build 0, 캡처 4+3, PPT 6장, `--verify` 75/75, 끊김 회색·흰색 0 | S-7~S-10 API 계약 보강(조치 기록·SQL 결과 표), 실제 API 연동은 W1-P4-05 | L |
| W1-P3-04 | FMC 에이전트 그래프 설계(router·diag·nl2sql·faq·critic) | jang_retail-chatbot/실습산출물/1주차/P3_설계/W1-P3-04_에이전트그래프설계서.md | 완료 | jang_retail-chatbot/실습산출물/1주차/P3_설계/W1-P3-04_검증.md — 5행·툴 스키마 JSON 5개 파싱·경로 END 도달·루프 상한 2 PASS(경로는 눈으로 확인) | LangGraph API 공식 문서 확인 표기(R-4) 구현 단계에서 | S |
| W1-P3-05 (추가) | FMC API·인터페이스·시퀀스 설계서와 코드 대조 검사기 | jang_retail-chatbot/실습산출물/1주차/P3_설계/W1-P3-05_{API설계서,인터페이스설계서,시퀀스다이어그램}.md, app/tools/{gen_api_design,check_api_docs}.py, P3_설계/W1-P3-05_검증.md | 부분 | 계약은 있음: [P3_설계/api/*.yaml](실습산출물/1주차/P3_설계/api/) 4개(lint 오류 0), 시퀀스 정본 `../산출물/sdd/01_planning/03_architecture/fmc_sequence_diagrams.md`(FSD-01~04)와 [W1-P3-01 §4](실습산출물/1주차/P3_설계/W1-P3-01_아키텍처설계서.md). 엔드포인트별 처리 함수·파일:줄 표, 서비스 사이 호출 표(타임아웃·오류), 코드↔문서 검사기는 없음. 본보기: 리테일 [W1-P3-05_API설계서.md](../실습산출물/1주차/P3_설계/W1-P3-05_API설계서.md)(엔드포인트 36·인터페이스 28행·시퀀스 15·검사기 V1~V7) | 리테일 생성기·검사기를 `app/tools/`에 복사해 FMC 서비스(api-gateway·chat-service·fmc-data·fmc-agent·retrieval-service·fmc-web)로 바꾸기, 런타임 OpenAPI 수집, 시퀀스는 정본 FSD 링크 + 빠진 구간만(J-5). fmc-web 작업이 끝난 뒤(호출 경로 대조 대상) | M |
| W1-P4-01 | k3d retail 재사용·PG/ES/Qdrant/LiteLLM·적재 Job | jang_retail-chatbot/실습산출물/1주차/app/scripts/*.sh, app/platform/k8s/base/**, app/platform/litellm/config.yaml | 완료 | [W1-P4-01_검증.md](실습산출물/1주차/P4_개발/W1-P4-01_검증.md) — verify-infra 25/25, 리테일 영향 0, bronze 6,056·중복 0 | 없음 | L |
| W1-P4-02 | api-gateway·chat-service 복사 + fmc-data(Python) 병렬 | jang_retail-chatbot/실습산출물/1주차/app/services/{api-gateway,chat-service,fmc-data} | 완료 | [W1-P4-02_검증.md](실습산출물/1주차/P4_개발/W1-P4-02_검증.md) — 49·71·91 시험(메인 재실행 동일), 원인 구간 15/15·오탐 0 | 없음 | L |
| W1-P4-03 | retrieval-service(프로토콜 문서 Hybrid RAG, Graph 제거) | jang_retail-chatbot/실습산출물/1주차/app/services/retrieval-service | 완료 | [W1-P4-03_검증.md](실습산출물/1주차/P4_개발/W1-P4-03_검증.md) — 57 passed, Neo4j 0, Recall@5 1.00(기준선) | 없음 | M |
| W1-P4-04 | fmc-agent(router·diag·nl2sql·faq·critic) + SQL 검사기 | jang_retail-chatbot/실습산출물/1주차/app/services/fmc-agent, app/tests/eval/*.json | 완료 | [W1-P4-04_검증.md](실습산출물/1주차/P4_개발/W1-P4-04_검증.md) — 81 passed, 차단 10/10(DB 0), EX 0.80(기준선) | S2 되묻기 규칙, 첫 토큰 p95 3초(실측 10~17초) — 코드 진단 문장 선출력 검토 | L |
| W1-P4-05 | fmc-web 실연동(스트리밍·SQL 표시·청록 점멸) | jang_retail-chatbot/실습산출물/1주차/app/services/fmc-web | 완료 | [W1-P4-05_검증.md](실습산출물/1주차/P4_개발/W1-P4-05_검증.md) — test 34/34, build 0, 실연동 S1 캡처 | 수집 경로·이력 화면 실데이터 캡처, 실데이터 끊김 화면 | L |
| W1-P5-01 | TS-S1~S4·CM 시나리오·커버리지 | jang_retail-chatbot/실습산출물/1주차/P5_테스트/W1-P5-01_테스트시나리오.md | 완료 | [W1-P5-01_검증.md](실습산출물/1주차/P5_테스트/W1-P5-01_검증.md) — 시나리오 39개(E2E 7), AC 30 전부 연결, Must 25 매핑. 실행 가능 12(있음 7·부분 5), 신규 27은 대상 서비스 없음(문서 기준 PASS) | 신규 27개는 P4 서비스(fmc-data·fmc-agent·fmc-web) 뒤 W1-P5-02에서 구현·실행 | M |
| W1-P5-02 | test-all.sh·통합 테스트·결과 수집 | jang_retail-chatbot/실습산출물/1주차/app/scripts/test-all.sh, app/tests/integration/**, P5_테스트/results/<RUN_TS>/ | 부분 | jang 쪽 스크립트·결과 없음. 기존 단위 테스트 코드: 산출물/services/fmc-simulator/tests, fmc-tracer/tests, fmc-fdc-lab/tests (코드 있음 — 실행 결과 별도 측정) | test-all.sh, 통합 시나리오 구현(장애 주입·차단·멱등), 실행·수정 루프 | M |
| W1-P6-01 | 이미지 8개 빌드·k3d import | jang_retail-chatbot/실습산출물/1주차/app/services/*/Dockerfile, app/scripts/build-all.sh, P6_빌드/W1-P6-01_검증.md | 없음 | P6_빌드/ 는 .gitkeep 만 있음; Dockerfile 대상 서비스 폴더 없음 | Dockerfile 8개·build-all.sh·trivy·크기 표(커밋은 사용자 확인 뒤) | M |
| W1-P7-01 | k3d 배포·Ingress·urls.sh | jang_retail-chatbot/실습산출물/1주차/app/platform/k8s/overlays/local/**, app/scripts/urls.sh, P7_배포/W1-P7-01_검증.md | 없음 | P7_배포/ 는 .gitkeep 만 있음; 매니페스트 없음 | 앱 6개 매니페스트·Ingress·Job, 스모크(S1~S4 curl), urls.sh | M |
| W1-P8-01 | Playwright E2E(S1~S4)·캡처 | jang_retail-chatbot/실습산출물/1주차/app/tests/e2e/**, app/scripts/e2e.sh, P8_검증/e2e/<RUN_TS>/ | 부분 | jang 쪽 없음. 시제품 E 용 브라우저 시험 코드 있음: 산출물/최종/FMC/시제품_E_모니터링/점검/{e2e_browser.js,e2e_headless.mjs} (코드 있음 — 실행 결과 별도 측정, 배포 시스템 대상 아님) | Playwright TS 프로젝트·헬퍼·4시나리오·장애 주입 연계, 실행·보고 | M |
| W1-P8-02 | FMC 테스트 결과 보고서(지표표 포함) | jang_retail-chatbot/실습산출물/1주차/app/tools/gen_test_report.py, P8_검증/W1-P8-02_테스트결과보고서_<RUN_TS>.md | 없음 | P8_검증/ 는 .gitkeep 만 있음; 입력(결과 XML) 없음. 원본 도구: 실습산출물/1주차/app/tools/gen_test_report.py | 도구 복사·FMC 지표 열 추가, 보고서 생성(P5-02·P8-01 선행) | S |
| W1-P8-03 | 1주차 실습 요약·색인 대조·URL 출력 | jang_retail-chatbot/실습산출물/1주차/1주차_실습요약.md, app/scripts/urls.sh | 없음 | jang 1주차에 1주차_실습요약.md 없음 | 선행 전부 후 요약·2주차 백로그·README §4 갱신. 교수님 W1-P8-03은 요약 외에 **응답 지연 분석·개선**도 했다(§7-3) — FMC도 같은 항목을 넣을지 결정 | S |

## 4. 2주차 — 프롬프트별 상태

프롬프트 원문: [실습자료/FMC_2주차_실습_프롬프트.md](실습자료/FMC_2주차_실습_프롬프트.md)

| ID | FMC 제목 | 기대 결과물(경로) | 현재 상태 | 근거 | 남은 일 | 크기 |
|---|---|---|---|---|---|---|
| W2-P1-01 | FMC 품질 기준선 측정(S1~S4)과 목표 설정 | jang_retail-chatbot/실습산출물/2주차/P1_기획/W2-P1-01_품질기준선.md, P1_기획/quick-eval/<RUN_TS>/, app/eval/quick_eval.py | 부분 | S1 판정 평가 코드·결과 있음: 산출물/services/fmc-tracer/src/fmc_tracer/evaluate.py, out/v02/evaluation.json(코드 있음 — 실행 결과 별도 측정). 2주차 폴더·S2~S4 기준선 없음. 재사용 원본: 실습산출물/2주차/app/eval/quick_eval.py(리테일) | 2주차 폴더·app 복사, 미니 20문항, S1~S4+TTFT 측정, 목표 확정. S2~S4는 에이전트·검색 코드가 없어 측정 불가 사유 기록 | M |
| W2-P1-02 | FMC 데이터 요구 정의(무엇을·얼마나·어떤 등급) | jang_retail-chatbot/실습산출물/2주차/P1_기획/W2-P1-02_데이터요구정의.md | 완료 | [W2-P1-02_검증.md](실습산출물/2주차/P1_기획/W2-P1-02_검증.md) — S1~S4 원천·품질 5종·정본 값 대조 17/17 PASS. 기준선 실패 원인은 W2-P1-01이 없어 가설 | Q-1~Q-10 사용자 결정(특히 Q-3 "어제" 질문 → 절대 날짜) | S |
| W2-P2-01 | FMC 데이터 원천 분석과 데이터명세서 | jang_retail-chatbot/실습산출물/2주차/P2_분석/W2-P2-01_데이터명세서.md, .xlsx, app/tools/gen_data_spec_xlsx.py | 완료 | [W2-P2-01_검증.md](실습산출물/2주차/P2_분석/W2-P2-01_검증.md) — 원천 9·사전 106·DQ 30·계보 15, `--verify` 35항목 PASS, 샘플 6,500행 실측 위반 0, 음성 시험 4/4 | 정본 수정 제안 P1~P5(데이터 계약 §8 수치 등) 반영 | M |
| W2-P2-02 | FMC 시뮬레이터·공개 문서 코퍼스 준비(생성·수집) | jang_retail-chatbot/실습산출물/2주차/app/data/tools/{generate,prepare_corpus,collect_news}.py, app/data/raw/manifest.json | 부분 | 산출물/services/fmc-simulator(생성기·sample·manifest·tests, 코드 있음 — 실행 결과 별도 측정), 산출물/services/fmc-secsgem-lab(sample·runs), 산출물/최종/FMC/FMC_자료_적재후보.csv(230행) | 문서 Bronze 적재·OCR 33건, 공개 CC BY 데이터 확보(다운로드 확인 필요), 언론·논문 수집기, 통합 manifest, 이용 조건 확인 | L |
| W2-P3-01 | FMC Airflow DataOps 파이프라인(fmc_ingest) 설계 | jang_retail-chatbot/실습산출물/2주차/P3_설계/W2-P3-01_파이프라인설계서.md | 완료 | [W2-P3-01_검증.md](실습산출물/2주차/P3_설계/W2-P3-01_검증.md) — 태스크 21 빈칸 0, 차단 경로 3/3, 정본 ID 13 실재, 링크 53 | ADR-205(제안)·NFR-07 경로 문구를 정본에 반영할지 결정, Airflow API 확인 필요 항목 | M |
| W2-P3-02 | 프로토콜 코퍼스 청킹·임베딩·인덱스 설계 | jang_retail-chatbot/실습산출물/2주차/P3_설계/W2-P3-02_RAG인덱스설계서.md, app/platform/data/*fmc-kb-v2.json | 완료 | [W2-P3-02_검증.md](실습산출물/2주차/P3_설계/W2-P3-02_검증.md) — 유형 5/5·메타데이터 17/17·JSON 파싱·인용·메시지 번호 정규식 시험 PASS | nori의 S6F11 분해 `_analyze` 실측(P4), F005-AC2 점수 정의(코사인) 정본 반영 | M |
| W2-P3-03 | AI 게이트웨이·FMC 에이전트 연동 최적화 설계 | jang_retail-chatbot/실습산출물/2주차/P3_설계/W2-P3-03_LLM연동설계서.md | 부분 | [W2-P3-03_검증.md](실습산출물/2주차/P3_설계/W2-P3-03_검증.md) — 노드 7 별칭·timeout·폴백 누락 0, 관측·캐시 표 빈칸 0. Mermaid 렌더·NFR-01 7.8B 재측정은 안 함 | Mermaid 렌더 확인, 7.8B 첫 토큰 측정, 정본 제안 P-1~P-7 결정 | M |
| W2-P3-04 | FMC 평가 설계(S1~S4 골든셋·장애 주입·게이트) | jang_retail-chatbot/실습산출물/2주차/P3_설계/W2-P3-04_평가설계서.md | 완료 | [W2-P3-04_검증.md](실습산출물/2주차/P3_설계/W2-P3-04_검증.md) — 골든셋 90(S1 20·S2 30·S3 20·S4 20, dev 60·holdout 30), 지표 M-1~M-20 게이트 빈칸 0 | 문항 본문·정답 SQL·gold 청크는 DB 스키마·인덱스 확정 뒤, judge 별칭 κ 보정 | M |
| W2-P4-01 | Airflow DAG·태스크 모듈 개발(fmc_ingest) | jang_retail-chatbot/실습산출물/2주차/app/dataops/{dags,lib,tests}, app/dataops/Dockerfile | 부분 | 재사용 가능 함수: 산출물/services/fmc-simulator/src/fmc_simulator/validate.py, 산출물/services/fmc-tracer/src/fmc_tracer/{replay,db,judge}.py(코드 있음 — 실행 결과 별도 측정). DAG·Dockerfile 없음 | DAG·lib·청킹·임베딩·색인·별칭 함수, Dockerfile, 단위 테스트, v0.1/v0.2 트레이서 입력 확인 | L |
| W2-P4-02 | 인덱스 버전·검색 파라미터화(retrieval-service, FC-08) | jang_retail-chatbot/실습산출물/2주차/app/services/retrieval-service, P3_설계/api/retrieval.yaml | 없음 | FMC 검색 서비스 없음(리테일 retrieval-service 복사 필요, 원본은 수정 금지) | 파라미터화, /index/info, redistribution 필터, grounded 표시, 테스트 | M |
| W2-P4-03 | AI 게이트웨이·FMC 에이전트 연동 최적화 개발 | jang_retail-chatbot/실습산출물/2주차/app/platform/litellm/config.yaml, app/services/{agent-orchestrator,chat-service,api-gateway}, app/prompts/agents, app/tests/perf/chat-ttft.js | 없음 | FMC 에이전트(FC-04~07)·fmc-data(FC-09) 코드 없음(fmc_todos.md T2~T5 planned) | litellm 설정, 노드별 모델·폴백, 검수 루프, message_usage Flyway V2, SSE 점검, k6 TTFT | L |
| W2-P4-04 | FMC 평가 하네스 개발(골든셋·지표·게이트) | jang_retail-chatbot/실습산출물/2주차/app/eval/{golden,run_eval.py,gate.py,calibrate.py}, app/tests/eval/test_golden.py | 부분 | S1 비교 코드만 있음: 산출물/services/fmc-tracer/src/fmc_tracer/evaluate.py(코드 있음 — 실행 결과 별도 측정) | golden_v1 90문항, run_eval(S1~S4·TTFT), gate, calibrate, 테스트 | L |
| W2-P5-01 | FMC 데이터 파이프라인 테스트 | jang_retail-chatbot/실습산출물/2주차/app/dataops/tests/test_dag_integrity.py, P5_테스트/W2-P5-01_파이프라인테스트_<RUN_TS>.md | 부분 | 시뮬레이터 테스트(determinism·ids·schema·anomalies·chamber_cycle), 트레이서 test_replay_pg.py(샘플 2회 적재 멱등)·test_judge.py — 코드 있음, 실행 결과 별도 측정. DAG 시험·보고서 없음 | DAG 무결성, 통합 실행 2회 멱등, 결함 탐지, 별칭 미교체, 로컬 전용 문서 배포 색인 0건 | M |
| W2-P5-02 | 평가 자동화와 개선 루프(실험 E0~E3) | jang_retail-chatbot/실습산출물/2주차/P5_테스트/eval-results/<RUN_TS>-E0~E3, W2-P5-02_실험비교_*.md, W2-P5-02_ADR-205_*.md | 없음 | 선행 P4-02~04·P7-01 없음 | E0~E3 실행, Δ·채택, 실패 군집, ADR-205(SDD에 추가) | L |
| W2-P6-01 | 이미지 빌드·CI 워크플로·GitHub 반영 | jang_retail-chatbot/실습산출물/2주차/app/scripts/build-all.sh, .github/workflows/fmc-ci.yml, app/scripts/pre-push-eval.sh | 없음 | FMC 빌드·CI 없음(.github 현황 미확인, 기존 파일 덮어쓰지 않도록 주의) | 빌드·import, CI 워크플로, pre-push 게이트, 푸시·태그(사용자 확인) | M |
| W2-P7-01 | Airflow 배포·파이프라인 실행·서비스 롤아웃 | jang_retail-chatbot/실습산출물/2주차/app/dataops/helm/values-local.yaml, P7_배포/W2-P7-01_적재실행결과_<RUN_TS>.md | 없음 | 선행 산출물 없음 | Helm 배포, 전체 적재 실행, 별칭 확인, 롤아웃, urls.sh. 24GB 자원 위험 | L |
| W2-P8-01 | 적재·품질 전후 비교와 E2E 회귀(데모 시나리오 4개) | jang_retail-chatbot/실습산출물/2주차/P8_검증/W2-P8-01_전후비교보고서.md, P8_검증/e2e/<RUN_TS>/ | 없음 | 선행 산출물 없음. 화면 시제품은 산출물/최종/FMC/시제품_E_모니터링(fmc-web 이전 전) | 적재 대조표, 기준선 대비, E2E 4개, 3줄 요약 | M |
| W2-P8-02 | FMC 2주차 정리와 다음 개선 백로그 | jang_retail-chatbot/실습산출물/2주차/2주차_실습요약.md, 00_산출물목록.md | 없음 | 선행 산출물 없음 | 수치 요약, 백로그 5개, 색인 대조, README §4·SESSION_CONTEXT 갱신 | S |

## 5. 사용자 결정이 필요한 것 (에이전트 보고에서 중복을 합침)

| # | 결정 | 왜 필요한가 | 제안 |
|---|---|---|---|
| D-1 | **모델과 첫 토큰 목표** | 정본 NFR-01(첫 토큰 p95 ≤ 3초)의 근거가 qwen2.5:3b 측정값인데, 실습 모델은 exaone3.5:7.8b로 바뀌었다. exaone은 함수 호출(tools)을 지원하지 않는다 | 진단은 "코드가 도구 호출 → 모델은 설명만"(ADR-203과 같은 방향). NFR-01 목표는 exaone 기준선을 잰 뒤 다시 정함 |
| D-2 | **DB 스키마 보강** | 질문 ②"어제 Step5 알람"을 하려면 `ops.alert`에 Step이 필요한데 없다. 값 이상 알람(F002·F008)을 담을 곳, `bronze.event`, silver·gold 정의, 마이그레이션 파일(V1__init.sql)이 없다. 데이터 계약 §8 샘플 수치(trace 3,832)도 실제(6,056)와 다르다 | 정본(FC-12·데이터 계약)부터 고치고 DDL을 SQL 파일로 분리 → W1-P3-02·P4-01 |
| D-3 | **API 계약 파일** | `fmc-data`·`fmc-agent` OpenAPI가 없다(게이트웨이 `/api/fmc/**` 경로, 판정 API 경로 미정) | W1-P3-01 다음 단계로 `P3_설계/api/{fmc-data,agent}.yaml` 작성(채팅·검색은 리테일 계약 재사용, 차이만 적기) |
| D-4 | **평가셋·코퍼스** | NL2SQL 30문항·프로토콜 질의 20개·공개 프로토콜 문서 코퍼스가 없다. 국가 R&D 보고서 171건은 이용 조건 미확인(로컬 전용) | 골든셋 90문항(S1 20·S2 30·S3 20·S4 20) 구성 확정, 코퍼스는 출처·이용 조건 표를 보여 드린 뒤 승인받고 수집 |
| D-5 | **1주차 범위** | 원문은 Vue3 목업·PPT·Playwright까지인데 FMC 화면은 순수 JS 시제품 E로 이미 있다 | 1주차는 시제품 E를 그대로 쓰고 Vue 이식·PPT는 뒤로(결정 필요) |
| D-6 | **2주차 파이프라인 위치** | Airflow DAG와 기존 적재 Job(FC-10, Container Apps Job)의 관계, 배치 DAG와 NFR-07 '15초 이내 반영'의 충돌 | 함수는 `fmc-tracer`에 두고 DAG는 감싸기만 → ADR-205로 기록. 실시간 경로는 기존 Job 유지 |
| D-7 | **매일 언론·논문 수집(교수님 의견)의 크기** | 6주 범위에 비해 큼 | 최소판 수집기만 2주차에, 등급·역할별 인사이트·대시보드는 확장으로 |
| D-8 | **기준선 측정 시점** | FMC 에이전트·`fmc-data`가 없어 2주차 P1-01 기준선에서 S2~S4는 '측정 불가'가 될 수 있다 | 1주차 코드(P4)를 먼저 끝내고 2주차 기준선을 잰다 |
| D-9 | 👍 피드백 지표 | 과제 성공 지표 4종 중 하나인데 정본 요구에 없다 | 넣을지 결정(넣으면 F006에 AC 추가) |

## 6. 권장 진행 순서

1. **정본 보강(문서)** — D-2(스키마·데이터 계약 수치), D-3(API 계약), D-1(NFR-01 근거 갱신). 이 폴더가 아니라 `산출물/sdd`·`산출물/최종/FMC`를 고친다(중복 금지).
2. **1주차 코드(P4)** — 리테일 1주차 `app/`에서 게이트웨이·채팅·검색·AI 게이트웨이를 `jang_retail-chatbot/실습산출물/1주차/app/`으로 복사 → `fmc-data`(트레이서 `judge`·`db` + 시제품 판정 Python화) → `fmc-agent`(진단·NL2SQL·설명) → 시제품 E 실연동. 서비스 폴더별 병렬 가능(R-9).
3. **1주차 P5~P8** — 장애 주입 시험(구간 적중률), 쓰기 차단 0건, E2E.
4. **2주차** — 기준선(D-8) → 데이터 요구·명세(데이터 계약 재사용) → 파이프라인·인덱스·LLM 연동·평가 설계 → 개발·실험.

## 7. 교수님 자료 대조 (2026-11-28 받은 `../강의자료/20261128/`)

### 7-1. 받은 파일 — 새 판이 아니다

| 파일 | 크기 | sha256 앞 12자리 | 같은 파일(이미 있음) | 상태 |
|---|---|---|---|---|
| `retail-chatbot.zip` | 378,552,394 | `cc7634a3a2d7` | `../실습자료/retail-chatbot.zip`(11-14 받음, 풀린 폴더 `../실습자료/retail-chatbot/`) | 정상 zip. 교수님 저장소 11-14 판(마지막 커밋 W1-P4-02) |
| `matchup-x-ai-contents.zip` | 31,338,425 | `cc2e35a8d8a3` | `../강의자료/_받은zip_261127/`(11-27 받음) | 끝이 잘린 zip(목록 없음). 11-27에 `.git`으로 복구한 결과가 `../강의자료/retail-chatbot/`(커밋 `7a0c651`, 11-21) |
| `Claude.zip` | 383,006 | `d98c0fd488bc` | `../강의자료/_받은zip_261127/`(11-27 받음) | 끝이 잘린 zip. 93개 저장소 중 2개만 들어 있음(복구본 `../강의자료/Claude_anthropics_261121/`) |

- 세 파일 모두 **바이트 단위로 이미 받은 파일과 같다**(sha256 일치). 새 주차(3주차) 프롬프트·새 작업 규칙·새 브랜치 전략·새 버전 고정·새 스킬/하네스 파일은 **없다**.
- 교수님 저장소의 `CLAUDE.md`(5,762바이트)는 11-14 판 그대로다. 브랜치 규칙(B-1~B-8)은 11-27 수업 판서 기준이라 zip에 없다 — 루트 `CLAUDE.md`가 정본.
- 확인 방법: `shasum -a 256`, zip 목록(`unzip -Z1`, 잘린 zip은 `bsdtar -tf`), 압축을 푼 사본과 기존 폴더 `diff -rq`(`.git`·`.env`·`node_modules`·`.venv` 제외). 압축 해제본은 저장소 밖 임시 폴더에만 두었다.

### 7-2. 교수님 저장소 최종본(11-21)에 있는데 FMC에 없는 것

| 교수님 산출물 | FMC 대응 | 조치 |
|---|---|---|
| W1-P3-05 API·인터페이스·시퀀스 설계서 + 검사기(프롬프트 파일 밖 추가분) | 계약 yaml 4개·정본 시퀀스만 있음 | §3에 W1-P3-05(추가) 행 추가 — 크기 M, fmc-web 작업 뒤 |
| W1-P5-02 통합 테스트 24개·`test-all` | 없음(§3 '부분') | 기존 남은 일 그대로 |
| W1-P6-01 이미지 빌드·스캔, W1-P7-01 배포·Ingress·시드 Job | 없음(§3 '없음') | 기존 남은 일 그대로 |
| W1-P8-01 Playwright E2E 7개, W1-P8-02 테스트 결과 보고서·집계 JSON | 없음/부분 | 기존 남은 일 그대로. 보고서 생성기 원본은 리테일 `../실습산출물/1주차/app/tools/gen_test_report.py` |
| W1-P8-03 1주차 요약 + **응답 지연 분석·개선**(`W1-P8-03_응답지연분석.md`) | 없음 | §7-3 참고 |

### 7-3. 교수님 W1-P8-03 응답 지연 개선 — FMC에 이미 있는 것과 빈 곳

| 교수님 조치(커밋 `436dec4`) | FMC 현재(코드 grep 기준, 실행 확인 아님) | 남은 일 |
|---|---|---|
| 키워드로 의도가 하나면 라우터 LLM 생략(`ROUTER_RULE_FIRST`) | 있음 — fmc-agent `router.py` 빠른 길(F1 단서 + 설비 ID, `ROUTER_FAST_PATH`) | F2·F3 질문에도 넓힐지 결정 |
| 첫 출력 전/후 시간 제한 분리(출력 중에는 전체 제한 없음) | chat-service `idleTimeout`(기본 60초) 있음. fmc-agent는 LLM 1회 상한(60/120초)만 — 스트림 감시 없음 | 긴 답변이 중간에 끊기는지 실측 뒤 판단 |
| LiteLLM `stream_timeout`·긴 `request_timeout` | `app/platform/litellm/config.yaml`에 `stream_timeout` 없음(모델별 `timeout` 60·120·30초, `request_timeout` 120초) | 확인 필요: LiteLLM 공식 문서의 `stream_timeout` 의미(R-4) |
