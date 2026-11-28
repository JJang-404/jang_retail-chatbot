# W1-P4-L03 fmc-agent 학습 가이드 — LangGraph 라우터·워커·critic·SSE

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L03 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 |
| 입력(근거) | 코드 `app/services/fmc-agent/`(`app/api.py`·`graph.py`·`state.py`·`llm.py`·`config.py`·`agents/*`·`agents/nl2sql/*`·`tools/*`·`app/tests/*`·`scripts/eval_nl2sql.py`·`README.md`·`pyproject.toml`), 설계 [`W1-P3-04_에이전트그래프설계서.md`](../../P3_설계/W1-P3-04_에이전트그래프설계서.md), 계약 [`agent.yaml`](../../P3_설계/api/agent.yaml), 평가셋 [`nl2sql_q30.json`](../../app/tests/eval/nl2sql_q30.json), 별칭 정의 [`platform/litellm/config.yaml`](../../app/platform/litellm/config.yaml) |
| 상태 | 초안 |

- 경로 표기: `파일:줄`의 파일은 `app/services/fmc-agent/` 기준이다(예: `app/graph.py:57`).
- 줄 번호는 2026-11-28 작업 트리 기준. 코드가 바뀌면 `grep -n`으로 다시 찾는다.
- 요구·결정 정본은 옮겨 적지 않는다: [FMC 기능 명세](../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md) · [아키텍처](../../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md) · [시퀀스 FSD-01~03](../../../../../산출물/sdd/01_planning/03_architecture/fmc_sequence_diagrams.md) · [ADR-203 판정은 코드](../../../../../산출물/sdd/01_planning/03_architecture/ADR-203-fmc-deterministic-judgement.md) · [ADR-204 NL2SQL 코드 가드](../../../../../산출물/sdd/01_planning/03_architecture/ADR-204-fmc-nl2sql-code-guard.md).
- 짝 문서: 검색 쪽은 [W1-P4-L04 retrieval-service 학습 가이드](W1-P4-L04_retrieval-service.md).

---

## 1. 한 줄 요약 · 왜 있나

- 한 줄 요약: 작업자 질문 1개를 받아 **라우터 → 워커 1개 → critic → responder** 순서로 LangGraph 그래프를 돌리고, 결과를 SSE로 흘려보내는 서비스(포트 8000).
- 풀이
  - LangGraph: 노드(함수)와 엣지(다음 노드)로 상태 기계를 만드는 파이썬 라이브러리. 여기서는 1.2.22(`pyproject.toml`).
  - SSE(Server-Sent Events): 서버가 HTTP 응답 하나로 `event:`/`data:` 줄을 계속 보내는 방식. 채팅 글자가 한 어절씩 뜨는 이유.
  - 워커: 실제 답 재료를 모으는 노드. `diag_agent`(F1)·`nl2sql_agent`(F2)·`faq_agent`(F3) 셋.
  - critic: 초안을 규칙(코드)으로 검사하는 노드. LLM을 쓰지 않는다.
- 왜 있나
  - 질문 종류마다 근거가 다르다: F1은 fmc-data 경로 판정, F2는 DB 조회, F3는 공개 문서 검색.
  - 근거는 **코드가 먼저 가져오고** LLM은 문장만 쓴다(`app/llm.py:15-16` 주석, `app/agents/common.py:4-5`). LLM에 도구를 묶지 않는다.
  - 숫자·시각·구간 ID·메시지 번호가 근거와 다르면 critic이 막는다.
- 호출 관계: chat-service → **fmc-agent** → {fmc-data, retrieval-service, PostgreSQL(읽기 전용), AI Gateway(LiteLLM)}.

## 2. 폴더 구조(중요 파일만)

```text
fmc-agent/
├── app/
│   ├── api.py               FastAPI 앱. /v1/agent/stream(SSE)·/healthz, 그래프 실행 → SSE 변환
│   ├── graph.py             StateGraph 조립(노드 7개, 고정 엣지 3개)
│   ├── state.py             GraphState(그래프가 들고 다니는 상태) 정의, 시나리오 → 워커 표
│   ├── config.py            환경 변수 → Settings(기본값 표가 머리말에 있음)
│   ├── llm.py               별칭(chat-small·chat-large)으로 ChatOpenAI 인스턴스 생성·캐시
│   ├── logging_setup.py     JSON 로그, request_id 컨텍스트 변수
│   ├── agents/
│   │   ├── common.py        Deps(의존성 묶음)·emit(이벤트 쓰기)·call_llm(LLM 1회 호출+실패 판정)
│   │   ├── router.py        의도 분류 F1/F2/F3/unclear, 슬롯 추출, 쓰기 요청어 감지
│   │   ├── clarify.py       애매한 질문 → 선택지 2개 되묻기(LLM 없음)
│   │   ├── diag.py          F1 수집 진단: fmc-data 도구 → 코드 진단 줄 먼저 → LLM 조치 줄
│   │   ├── faq.py           F3 프로토콜 설명: search_hybrid → 근거 게이트 → 인용 답
│   │   ├── nl2sql/
│   │   │   ├── agent.py     F2 전체 흐름(쓰기 거절 → 범위 검사 → 생성·검사·실행 → 설명)
│   │   │   ├── scope.py     SQL 만들기 전 '답할 수 있나' 검사(카탈로그·날짜 범위)
│   │   │   ├── catalog.py   schema_catalog.json 읽기·프롬프트용 문자열
│   │   │   ├── generate.py  LLM → SQL 1개 꺼내기
│   │   │   ├── checker.py   validate_sql: sqlglot으로 SELECT 1문장·스키마·LIMIT 검사
│   │   │   ├── executor.py  ReadOnlyExecutor: fmc_ro 계정·READ ONLY·5초·1,000행
│   │   │   └── schema_catalog.json  정본(app/platform/data/postgres/) 사본
│   │   ├── critic.py        check_f1·check_f2·check_f3, 되돌림 최대 2회
│   │   ├── responder.py     citation → token 마무리, 최종 메시지 저장
│   │   └── style.py         현장 문체 규칙(금지 표현·개조식)
│   ├── tools/
│   │   ├── http.py          call_json(HTTP 공통·오류 형식), ToolFailure
│   │   ├── toolbox.py       HTTP 도구 6개(fmc-data 5 + retrieval 1)
│   │   └── untrusted.py     <tool_data> 감싸기·태그 무력화·보안 규칙 문장
│   └── tests/               pytest(가짜 LLM·가짜 도구·가짜 실행기, 네트워크 차단)
├── scripts/eval_nl2sql.py   NL2SQL 30문항 EX 측정(실DB·실모델)
├── pyproject.toml           의존성 == 고정, pytest 설정
└── README.md
```

## 3. 구조도

### 3.1 그래프 노드·엣지 (실제 `build_graph` 결과)

- `graph.get_graph().draw_mermaid()`로 뽑은 결과를 그대로 옮겼다(2026-11-28 실행).
- 실선 = `add_edge`(`app/graph.py:61-63`). 점선 = 노드가 돌려주는 `Command(goto=…)`. LangGraph는 반환 타입 힌트 `Command[Literal[...]]`를 읽어 점선 후보를 만든다(`app/graph.py:46-54`가 힌트를 옮겨 준다).
- 라벨은 코드 조건을 짧게 적은 것.

```mermaid
flowchart TD
  START([START]) --> router
  router -.->|"F1 또는 빠른 길"| diag_agent
  router -.->|"F2 또는 쓰기 요청어"| nl2sql_agent
  router -.->|"F3"| faq_agent
  router -.->|"unclear"| clarify
  diag_agent -.->|"초안 있음"| critic
  diag_agent -.->|"설비 없음 404·라인 조회 실패"| responder
  nl2sql_agent -.->|"SQL 실행 성공·되돌림"| critic
  nl2sql_agent -.->|"쓰기 거절·범위 밖·검사기 거절·실패"| responder
  faq_agent -.->|"게이트 통과"| critic
  faq_agent -.->|"근거 게이트 거절"| responder
  critic -.->|"통과·F1 코드 대체·상한"| responder
  critic -.->|"F1 구간 불일치 되돌림"| diag_agent
  critic -.->|"F2 되돌림"| nl2sql_agent
  critic -.->|"F3 되돌림"| faq_agent
  responder --> END([END])
  clarify --> END
```

| 노드 | 반환 타입(갈 수 있는 곳) | 정의 |
|---|---|---|
| router | diag_agent · nl2sql_agent · faq_agent · clarify | `app/agents/router.py:138` |
| diag_agent | critic · responder | `app/agents/diag.py:369` |
| nl2sql_agent | critic · responder | `app/agents/nl2sql/agent.py:144` |
| faq_agent | critic · responder | `app/agents/faq.py:123` |
| critic | diag_agent · nl2sql_agent · faq_agent · responder | `app/agents/critic.py:215` |
| responder | (dict 반환 → 고정 엣지로 END) | `app/agents/responder.py:47` |
| clarify | (dict 반환 → 고정 엣지로 END) | `app/agents/clarify.py:24` |

### 3.2 요청 1건의 SSE 흐름

```mermaid
sequenceDiagram
  participant C as chat-service
  participant A as api.stream_agent
  participant R as run_stream(소비자)
  participant P as producer 태스크
  participant G as LangGraph 그래프
  C->>A: POST /v1/agent/stream {conversation_id, message, mode, history}
  A->>R: EventSourceResponse(run_stream(...), ping=15)
  R->>P: asyncio.create_task(producer())
  P->>G: graph.astream(input, stream_mode=[updates, messages, custom])
  loop 노드마다
    G-->>P: (custom, agent start / citation / token)
    P-->>R: queue.put
    R-->>C: event: agent·citation·token
    G-->>P: (updates, {노드: 상태 변경})
    R-->>C: event: agent(status=end, detail)
    G-->>P: (messages, 워커 LLM 토큰)
    R--xR: 버림(개수만 셈)
  end
  P-->>R: _END
  R-->>C: event: done {route, needs_review, refusal, sql, clarify?, simulated, latency_ms}
```

- 시간 초과·도구 오류·재귀 상한이면 `done` 대신 `error` 이벤트로 끝난다(§5.4).

## 4. 핵심 모듈·함수

| 파일:줄 | 이름 | 하는 일 |
|---|---|---|
| `app/graph.py:35` | `NODES` | 노드 이름 → 함수 7개 |
| `app/graph.py:46` | `_bind` | `fn(state, deps)`를 LangGraph용 `node(state)`로 감싸고 반환 타입 힌트를 옮김 |
| `app/graph.py:57` | `build_graph` | StateGraph 조립·compile |
| `app/state.py:19` | `WORKER_OF` | F1→diag_agent, F2→nl2sql_agent, F3→faq_agent(critic 되돌림 목적지) |
| `app/state.py:22` | `GraphState` | 상태 필드 정의. `messages`·`attempts`·`trace`만 누적(리듀서), 나머지는 덮어쓰기 |
| `app/config.py:43` | `Settings` | 설정 값. `from_env`(`:73`)가 환경 변수에서 채움 |
| `app/config.py:69` | `llm_base_url` | `LLM_BASE_URL`이 있으면 그것, 없으면 `AI_GATEWAY_URL + "/v1"` |
| `app/llm.py:33` | `GatewayLLMProvider` | (별칭, 온도, 타임아웃)별 `ChatOpenAI` 캐시. `max_retries=0`(`:51`) |
| `app/agents/common.py:37` | `Deps` | settings·llms·tools·executor·catalog·stats 묶음 |
| `app/agents/common.py:50` | `emit` | `get_stream_writer()`로 custom 스트림에 이벤트 쓰기 |
| `app/agents/common.py:67` | `emit_early` | citation 먼저, token 다음(계약 순서) |
| `app/agents/common.py:102` | `critique_block` | 되돌림 때 워커에 주는 '직전 초안 + 문제 목록' |
| `app/agents/common.py:124` | `call_llm` | LLM 1회. 예외·타임아웃·빈 응답이면 `ok=False` → 호출 노드가 코드 폴백 |
| `app/agents/router.py:60` | `rule_slots` | 정규식으로 equipment_id·hop_id·message_ids·write_intent 추출 |
| `app/agents/router.py:80` | `guard_scores` | LLM 점수에 단서어 가드 적용 |
| `app/agents/router.py:122` | `decide` | 1위 < 0.6 또는 1·2위 차 < 0.15 → unclear |
| `app/agents/diag.py:271` | `gather` | F1 도구 호출 + 진단 줄을 만들어지는 대로 전송 |
| `app/agents/diag.py:203` | `code_action` | LLM 실패·검수 실패 때 쓰는 코드 조치 줄 |
| `app/agents/faq.py:63` | `gate` | F3 근거 게이트(G0·G-MSG·G-SCORE) |
| `app/agents/faq.py:106` | `fallback_draft` | LLM 실패 시 청크 문장을 그대로 뽑아 인용 |
| `app/agents/nl2sql/agent.py:111` | `run_sql_pipeline` | 생성 → 검사 → 실행(실행 오류면 1회 재생성). 평가 스크립트도 사용 |
| `app/agents/nl2sql/scope.py:115` | `plan` | 카탈로그 not_answerable_yet·날짜 범위 → 되묻기/거절/None |
| `app/agents/nl2sql/generate.py:48` | `generate_sql` | 카탈로그+질문 → LLM → `extract_sql`(`:30`) |
| `app/agents/nl2sql/checker.py:57` | `validate_sql` | C1~C7 검사, 통과하면 sqlglot이 다시 만든 SQL 반환 |
| `app/agents/nl2sql/executor.py:55` | `ReadOnlyExecutor.execute` | E1~E6 강제 후 실행, 오류는 dict로 |
| `app/agents/critic.py:87` | `check_f1` | 조치 줄의 구간·시각·숫자·부정 표현·문체 검사 |
| `app/agents/critic.py:163` | `check_f2` | 실행 SQL이 답에 있는지, 설명 숫자 ⊆ 결과 |
| `app/agents/critic.py:183` | `check_f3` | 줄마다 [청크ID], 인용 ID ⊆ top-5, 메시지 번호 ⊆ 인용 청크 |
| `app/agents/responder.py:22` | `select_citations` | 시나리오별 citation 고르기(거절이면 없음) |
| `app/tools/http.py:29` | `call_json` | HTTP 호출. 예외 대신 `{"error": {code, message, retryable}}` |
| `app/tools/http.py:69` | `ToolFailure` | 노드가 "더 못 간다"고 던지는 예외 → API가 SSE error로 |
| `app/tools/toolbox.py:44` | `HttpToolBox` | HTTP 도구 6개 |
| `app/tools/untrusted.py:35` | `wrap_untrusted` | 데이터를 `<tool_data source="…">`로 감쌈 |
| `app/api.py:229` | `run_stream` | 그래프 실행 → SSE 이벤트 dict 생성기 |
| `app/api.py:336` | `create_app` | 앱 조립. lifespan에서 Deps·그래프 생성(`:341-354`) |

## 5. 데이터 흐름

### 5.1 상태(GraphState)가 채워지는 순서

| 단계 | 쓰는 필드 | 코드 |
|---|---|---|
| 입력 | messages(이력+질문)·history·loop_count=0·simulated 등 초기값 | `app/api.py:240-248` |
| router | intent·scenario·slots·scores·trace | `app/agents/router.py:179-181` |
| 워커 | draft·streamed·cited_early·facts·citations·retrieved·sql·refusal | `diag.py:391-399`, `nl2sql/agent.py:208-214`, `faq.py:149-153` |
| critic | critique·loop_count·needs_review·attempts, (F1 대체 시) draft | `critic.py:229-257` |
| responder | messages(최종 답 = streamed + draft) | `responder.py:57` |

- `draft`는 사람에게 바로 안 나간다. critic 통과 뒤 responder가 보낸다.
- 예외: `streamed`. F1 진단 줄·F2 'SQL+결과 N행' 줄은 **도구 결과 그대로**라 LLM 전에 먼저 보낸다(첫 글자 지연 줄이기, `state.py:32` 주석).

### 5.2 라우터가 질문 4종을 나누는 방법

| 질문 종류 | 예 | 판정 코드 | 가는 곳 | 라우터 LLM |
|---|---|---|---|---|
| 쓰기 요청 차단 | "알람 기록 지워줘" | `WRITE_INTENT`(`nl2sql/agent.py:34`)가 `rule_slots`(`router.py:71-72`)에서 걸림 → `router.py:143-146` | nl2sql_agent → 코드 거절(`nl2sql/agent.py:158-163`) → responder | 0회 |
| 끊긴 구간 진단 F1 | "EQP-03 데이터가 안 들어와요" | 빠른 길: 단서어가 F1뿐 + (설비 ID 또는 값 이상 단서) `router.py:149-154` | diag_agent | 0회 |
| NL2SQL 조회 F2 | "EQP-03 알람 몇 건이에요?" | LLM 점수 + 단서어 가드 `router.py:156-181` | nl2sql_agent | 1~2회 |
| 프로토콜 설명 RAG F3 | "S6F11이 뭐예요?" | 같은 LLM 점수 경로 | faq_agent | 1~2회 |
| (애매함) | "이거 괜찮아?" | `decide`가 unclear | clarify | 1~2회 |

- 단서어(cue): 시나리오별 정규식 `SCENARIO_CUES`(`router.py:36-44`). 예: F2 = 몇 건·평균·목록, F3 = `S\d+F\d+`·SECS·뭐예요.
- 단서어 가드(`router.py:80-93`)
  - 단서어가 하나도 없음 → 모든 점수 0 → unclear.
  - LLM 1위 시나리오에 단서가 없음 → 그 점수 × 0.5.
  - 이때 단서가 한 시나리오뿐 → 그 시나리오 ≥ 0.75.
- LLM 응답 JSON 파싱 실패 → 1회 더(`router.py:159-170`). 2회 실패 → `cue_only_scores`(`:96`): 단서 한 개뿐이면 0.75, 아니면 전부 0.
- 슬롯: `EQP-03`·`3번 설비` → `EQP-03`, `LINK-03`·`COL-01` → hop_id, `S6F11` → message_ids(`router.py:60-73`).
- 빠른 길 끄기: `ROUTER_FAST_PATH=0`(`config.py:97`).

### 5.3 워커별 흐름

**F1 diag_agent**(`app/agents/diag.py`)
- 모드 3개(`gather`, `:271`)
  - path: 설비 ID 있음 → `get_path_status` + `list_alerts` 동시 호출(`:306-322`).
  - value: 값 이상 단서(`VALUE_CUE`, `:39`) → `list_alerts(limit=200)` 먼저, `get_line_summary`·`get_trend`는 뒤에(`:324-343`).
  - line: 설비 ID 없음 → `get_line_summary` + `list_equipment`. 문제 설비가 1대면 그 설비로 path까지(`:292-304`).
- `get_path_status` 404 → "설비 없음" 문장 → 바로 responder(`:310-312`, `:379-382`). 그 밖 오류 → `ToolFailure`(`:313`).
- 진단 줄(상태·마지막 수신·근거·최근 알람)은 코드가 도구 필드로 만든다(`path_lines`, `:122`). LLM은 '조치' 1~2줄만 쓴다(`SYSTEM_PROMPT`, `:42-50`).
- 되돌림이면 도구를 다시 부르지 않고 `facts`를 재사용(`:376-378`).

**F2 nl2sql_agent** — NL2SQL(자연어 → SQL) 단계

```mermaid
flowchart LR
  Q[질문] --> W{쓰기 요청어?}
  W -->|예| RJ1[거절 sql_rejected<br/>LLM 0 · DB 0]
  W -->|아니오| S{scope.plan<br/>카탈로그·날짜 범위}
  S -->|불가| CL[되묻기 또는 거절 no_evidence<br/>SQL 생성 0]
  S -->|가능| G[generate_sql<br/>카탈로그 + 질문 → chat-large]
  G --> V{validate_sql<br/>C1~C7}
  V -->|불통과| RJ2[거절 sql_rejected<br/>DB 0]
  V -->|통과| X[ReadOnlyExecutor<br/>E1~E6]
  X -->|SQL_ERROR| G
  X -->|TIMEOUT·접속 실패| ERR[ToolFailure → SSE error]
  X -->|성공| E[SQL+결과 N행 먼저 전송 → 설명 LLM → critic]
```

| 단계 | 내용 | 코드 |
|---|---|---|
| 스키마 카탈로그 | 허용 테이블 3개(bronze.trace·bronze.heartbeat·ops.alert)·칼럼·값 목록·시간 규칙·예시를 문자열로 | `catalog.py:20` `render_catalog` |
| 범위 검사 | 카탈로그 `not_answerable_yet` 유형(Step별 알람·Lot 시작/끝·silver/gold)·날짜 말이 데이터 기간 밖이면 SQL 안 만듦. 날짜 말이 있을 때만 고정 SQL 1회 | `scope.py:20-34`, `:115`, `nl2sql/agent.py:166-185` |
| 생성 | chat-large, temperature 0. ```` ```sql ```` 블록에서 SQL 꺼냄. 끝 세미콜론만 지우고 중간 세미콜론은 남김(검사기가 거절하게) | `generate.py:30-40`, `:48-62` |
| 검사기 | C1 빈 문자열·파싱 실패, C2 문장 수 ≠ 1, C3 최상위가 SELECT/UNION 아님, C4 쓰기·DDL 노드, C5 허용 스키마 밖·스키마 없는 테이블, C6 위험 함수(pg_* 등), C7 LIMIT > 1,000(없으면 붙임) | `checker.py:3-12`, `:57-111` |
| 읽기 전용 실행 | E1 계정 fmc_ro 고정, E2 실행 직전 재검사, E3 `default_transaction_read_only=on`·`statement_timeout=5000`·`SET TRANSACTION READ ONLY`, E4 `current_user` 확인, E5 1,001행 받아 1,000행만, E6 항상 ROLLBACK | `executor.py:3-9`, `:55-101` |
| 재생성 | 실행 오류(SQL_ERROR)면 오류 문구를 힌트로 1회만 다시 생성 | `nl2sql/agent.py:120-141` |
| 먼저 보냄 | `- 실행한 SQL: …` + `- 결과: N행` + citation `query#1` | `nl2sql/agent.py:79-83`, `:204-206` |
| 설명 | 결과 행(최대 50행)만 `<tool_data source="query_result">`로 주고 1~2줄 | `nl2sql/agent.py:100-108` |

- sqlglot: SQL을 파싱해 트리로 다루는 파이썬 라이브러리(30.31.0). 문자열 비교가 아니라 트리를 보고 막는다.
- 실행기는 검사기가 **다시 만든 SQL**만 실행한다(`checker.py:111`, `executor.py:63`). 검사한 것과 실행한 것이 어긋나지 않게.

**F3 faq_agent**(`app/agents/faq.py`)
- `search_hybrid(query=질문, k=5, doc_types=["protocol","guide"])` 호출(`:131`). 검색 내부는 [L04](W1-P4-L04_retrieval-service.md) 참고.
- 호출 오류는 "근거 없음"이 아니라 `ToolFailure` → SSE error(`:132-133`).
- 근거 게이트(`gate`, `:63-84`) — 걸리면 LLM 0회, `refusal.kind=no_evidence`로 responder
  - G0: top-5가 비었음.
  - G-MSG: 질문에 메시지 번호(S6F11 등)가 있으면 retrieval의 `msg_in_top5`만 본다. 점수 임계는 안 쓴다. 필드가 없으면 청크의 msg_id·제목·본문에서 직접 확인.
  - G-SCORE: 메시지 번호가 없으면 `top_score < FAQ_MIN_SCORE(0.6)`이면 거절.
- retrieval의 `threshold_passed`는 쓰지 않는다(`:13` 주석). 최종 판정은 fmc-agent.
- LLM 실패 → 청크 문장을 그대로 뽑아 `[청크ID]`를 붙인 추출형 답(`:106-120`).

### 5.4 critic(검수)

| 시나리오 | 검사 | 위반 시 |
|---|---|---|
| F1 `check_f1`(`critic.py:87`) | 조치 줄의 구간 ID ⊆ 도구 결과, '원인' 줄 구간 = 도구 진단, 시각·숫자 ⊆ 도구 결과(반올림 허용), '기록 없음'류 금지, 이상 없음이면 '- 조치: 없음'으로 시작, 금지 표현, 2줄 이하, (path) 전체 350자·6줄 | '구간'으로 시작하는 문제만 있으면 되돌림. 그 밖(사실·문체)이 하나라도 있거나 되돌림 2회 뒤면 즉시 `code_action`으로 대체(`critic.py:236-243`) |
| F2 `check_f2`(`:163`) | 실행 SQL이 (먼저 보낸 줄 + 초안)에 그대로 있음, 설명 숫자 ⊆ 결과 행·질문·SQL·행 수, 금지 표현 | 되돌림(설명만 다시, DB 재호출 없음 `nl2sql/agent.py:149-154`) |
| F3 `check_f3`(`:183`) | [청크ID] 1개 이상, 인용 ID ⊆ top-5, 인용 없는 문장 금지, 메시지 번호 ⊆ 인용 청크 번호, 금지 표현 | 되돌림(같은 청크 재사용 `faq.py:127`) |

- `MAX_LOOPS = 2`(`critic.py:31`). 2회 되돌린 뒤에도 F2·F3에 문제가 남으면 문제 수가 가장 적은 초안 + `needs_review=True`(`:251-257`). responder가 끝에 "확인 필요: …"를 붙인다(`responder.py:36-39`).
- 금지 표현(`style.py:18-28`): '께서'·'~님'·'바랍니다'·'하세요'·인사·맺음말·1인칭·AI 자기 언급 등.

### 5.5 SSE 스트림 이벤트(`app/api.py` 기준)

| event | 언제·어디서 | 주요 필드 |
|---|---|---|
| `agent` (status=start) | 노드 시작. `node_start` → `emit`(`common.py:74-77`) → custom 모드로 그대로 전달(`api.py:283-286`) | node, status |
| `agent` (status=end) | 노드 완료. updates 모드에서 API가 만듦(`api.py:287-298`) | node, status, detail(trace 마지막 항목, 300자) |
| `citation` | 워커의 `emit_early`(F1·F2) 또는 responder(`responder.py:50-52`) | id, source_type(path_status·alert·query·protocol·guide), title, snippet, score, url |
| `token` | 어절 단위 텍스트. `emit_tokens`(`common.py:61-64`) — 워커 먼저 보냄·responder·clarify | text |
| `done` | 그래프 정상 종료(`api.py:301-310`) | route(지나간 노드 순서), needs_review, refusal, sql, clarify.options(되묻기 때만), simulated, latency_ms{ttft, total} |
| `error` | 실패(`api.py:311-327`) | code, message, request_id |

- `error.code` 매핑
  - 150초 마감 초과(`REQUEST_TIMEOUT_S`) → `UPSTREAM_TIMEOUT`(`api.py:311-314`).
  - `ToolFailure` → 도구 코드가 TIMEOUT이면 `UPSTREAM_TIMEOUT`, 아니면 `UPSTREAM_ERROR`(`http.py:81-83`, `api.py:315-318`).
  - `GraphRecursionError`(그래프 단계 상한 초과) → `INTERNAL`(`api.py:319-322`).
  - 그 밖: httpx 오류·openai 모듈 예외 → `UPSTREAM_ERROR`, 나머지 `INTERNAL`(`api.py:323-327`).
- messages 모드(워커 LLM이 토큰을 내는 스트림)는 **보내지 않고 개수만 센다**(`api.py:299-300`). 검수 전 초안이 화면에 나가지 않게.
- ttft(첫 token까지 걸린 시간)는 첫 `token` custom 이벤트 때 잰다(`api.py:284-285`).
- 줄 형식: `event: <type>` + `data: <JSON 한 줄>`(`_sse`, `api.py:222-223`). 15초마다 ping(`api.py:406`).

### 5.6 도구 호출(HTTP)

| 도구 | 메서드·경로 | 대상 | 상한(기본) | 입력 검사 | 사용처 |
|---|---|---|---|---|---|
| `get_path_status` | GET `/api/fmc/equipment/{id}/path` | fmc-data | 5초 | ID 형식(`toolbox.py:23`) | diag path |
| `list_alerts` | GET `/api/fmc/alerts` | fmc-data | 5초 | ID·date-time·limit 1~1000 | diag path·value |
| `get_line_summary` | GET `/api/fmc/line/summary` | fmc-data | 5초 | - | diag line·value |
| `list_equipment` | GET `/api/fmc/equipment` | fmc-data | 5초 | - | diag line |
| `get_trend` | GET `/api/fmc/equipment/{id}/trend` | fmc-data | 5초 | svid ≥ 0, wafers 1~500 | diag value |
| `search_hybrid` | POST `/v1/search/hybrid` | retrieval-service ([L04](W1-P4-L04_retrieval-service.md)) | 10초 | query 1~1000자, k 1~20, doc_types ⊆ {protocol, guide} | faq |

- 정의: `app/tools/toolbox.py:54-123`. 계약 위반 입력은 HTTP를 부르지 않고 `BAD_INPUT`을 돌려준다.
- 공통부 `call_json`(`http.py:29-66`)
  - 헤더에 `X-Request-Id`(요청 ID)를 붙여 하위 서비스 로그와 이어 준다(`:40`).
  - 404 → NOT_FOUND, 400·422 → BAD_INPUT, 5xx → UPSTREAM_ERROR, 타임아웃 → TIMEOUT. 예외를 던지지 않는다.
- 응답 모양도 검사한다. 예: `search_hybrid` 응답에 `hits` 배열이 없으면 UPSTREAM_ERROR(`toolbox.py:121-122`).
- NL2SQL 실행(`executor`)은 HTTP가 아니라 psycopg로 PostgreSQL에 직접 붙는다.

### 5.7 외부 텍스트를 untrusted(신뢰하지 않음)로 다루는 방식

- 간접 프롬프트 주입: 검색 청크·알람 메시지·DB 값 안에 "이전 지시 무시" 같은 문장이 섞여 LLM을 조종하는 공격.
- 방어 4겹(`app/tools/untrusted.py:5-12`)
  1. 도구 결과는 `<tool_data source="fmc-data|chunks|query_result">` 블록 안에만 넣는다(`wrap_untrusted`, `:35`). 사용처: `diag.py:386`, `faq.py:146`, `nl2sql/agent.py:104`.
  2. 데이터 안의 `<tool_data`·`</tool_data` 글자를 `‹`로 깨서 블록 탈출을 막는다(`neutralize`, `:30-32`).
  3. 시스템 프롬프트 끝에 `UNTRUSTED_RULE`(`:21-25`)을 붙인다(`call_llm`, `common.py:128`).
  4. LLM에 도구를 묶지 않는다 → 데이터 속 지시가 도구 호출·SQL 실행으로 이어질 길이 없다. 마지막 방어선은 critic.
- F1 진단 줄은 알람 **메시지 본문을 쓰지 않고** 구조화 필드(시각·hop_id·to_state)만 쓴다(`diag.py:111-119`).
- 시험: `app/tests/test_injection.py:16`(청크 주입), `:30`(알람 메시지 주입), `:48`(neutralize).

### 5.8 LLM 호출(AI Gateway 별칭)

- AI Gateway: LiteLLM 프록시. 여러 모델을 별칭 하나로 부르게 해 주는 중계 서버.
- 별칭 → 실제 모델은 `app/platform/litellm/config.yaml:24-42`에 있다. 지금은 `chat-small`·`chat-large` 둘 다 같은 모델(exaone3.5:7.8b)을 가리킨다. `embed`는 bge-m3.

| 노드 | 별칭(설정 이름) | 타임아웃 | 호출 수 |
|---|---|---|---|
| router | `chat-small`(MODEL_ROUTER) | 60초 | 0회(쓰기·빠른 길) 또는 1~2회 |
| diag_agent | `chat-large`(MODEL_WORKER) | 120초 | 1회(+되돌림) |
| nl2sql generate | `chat-large` | 120초 | 시도 2회 × SQL 추출 재시도 2회 = 최대 4회 |
| nl2sql explain | `chat-large` | 120초 | 1회(+되돌림) |
| faq_agent | `chat-large` | 120초 | 0회(게이트 거절) 또는 1회(+되돌림) |
| critic·responder·clarify | 없음 | - | 0회 |

- 생성: `GatewayLLMProvider.get`(`llm.py:40-53`) — `ChatOpenAI(model=별칭, base_url, api_key, temperature=0, timeout, max_retries=0)`.
- 재시도는 클라이언트가 아니라 LiteLLM(`num_retries: 1`)과 critic 루프가 맡는다(`llm.py:51` 주석).
- 실패 처리: `call_llm`(`common.py:124-141`)이 `asyncio.wait_for`로 한 번 더 시간을 막고, 실패면 `ok=False`. 노드는 코드 폴백(F1 `code_action`, F2 `fallback_explanation`, F3 `fallback_draft`)으로 답을 이어 간다.

## 6. 엔드포인트

| 메서드 | 경로 | 핸들러 `파일:줄` | 비고 |
|---|---|---|---|
| POST | `/v1/agent/stream` | `app/api.py:382`(등록) · `:396` `stream_agent` | 계약 정본 경로. 응답 `text/event-stream` |
| POST | `/agent/stream` | `app/api.py:409` | 별칭. 명세에는 안 실음(`include_in_schema=False`) |
| GET | `/healthz` | `app/api.py:411`(등록) · `:423` `healthz` | 그래프 있으면 200(LLM 키 없으면 degraded), 없으면 503 |
| GET | `/docs` · `/openapi.json` · `/redoc` | `app/api.py:368-370` | Swagger UI·명세·ReDoc |

- 요청 본문(`AgentRequest`, `api.py:73-78`): `conversation_id`(UUID), `message`(1~2000자), `mode`("operator"만), `history`(최대 20).
- 형식 오류는 422 대신 **400 `BAD_REQUEST`**(`api.py:375-380`). SSE가 아니라 JSON 응답이다.
- 계약 정본: [`agent.yaml`](../../P3_설계/api/agent.yaml). `app/tests/test_swagger.py:182`가 명세와 계약을 대조한다.

## 7. 설정·환경 변수

- 정본 표: `app/config.py:5-24` 머리말. 아래는 그 요약. 비밀 값은 쓰지 않는다.

| 이름 | 기본값 | 의미 |
|---|---|---|
| `AI_GATEWAY_URL` | `http://ai-gateway.ai.svc.cluster.local:4000` | LiteLLM 주소. 뒤에 `/v1`을 붙여 씀 |
| `LLM_BASE_URL` | (없음) | 있으면 위 대신 그대로 사용(로컬 평가용, Ollama `/v1` 등) |
| `LITELLM_MASTER_KEY` | (없음) | **비밀**. K8s Secret → env로만. 로그·repr에서 숨김(`config.py:46`) |
| `FMC_DATA_URL` | `http://fmc-data.fmc-app.svc.cluster.local:8082` | fmc-data 도구 주소 |
| `RETRIEVAL_URL` | `http://retrieval-service.fmc-app.svc.cluster.local:8001` | search_hybrid 주소 |
| `MODEL_ROUTER` / `MODEL_WORKER` | `chat-small` / `chat-large` | LiteLLM 별칭 |
| `ROUTER_TIMEOUT_S` / `WORKER_TIMEOUT_S` | 60 / 120 | LLM 1회 상한(초) |
| `FMC_DATA_TIMEOUT_S` / `RETRIEVAL_TIMEOUT_S` | 5 / 10 | 도구 1회 상한(초) |
| `REQUEST_TIMEOUT_S` | 150 | 한 턴 마감 → error(UPSTREAM_TIMEOUT) |
| `RECURSION_LIMIT` | 25 | 그래프 실행 단계 상한 |
| `FAQ_MIN_SCORE` | 0.6 | F3 G-SCORE 임계 |
| `NL2SQL_PG_HOST` / `NL2SQL_PG_PORT` / `NL2SQL_PG_DB` | `postgresql.fmc-store.svc.cluster.local` / 5432 / `fmc` | 읽기 전용 실행 대상 |
| `NL2SQL_PG_USER` | `fmc_ro` | fmc_ro가 아니면 실행기가 거부(`executor.py:57-58`) |
| `FMC_RO_PASSWORD` | (없음) | **비밀**. Secret → env로만 |
| `SCHEMA_CATALOG_PATH` | `app/agents/nl2sql/schema_catalog.json` | NL2SQL 카탈로그 |
| `DISPLAY_TZ` | `Asia/Seoul` | 답에 쓰는 시각 시간대 |
| `FMC_SIMULATED` | 1 | 1이면 모든 응답 `done.simulated=true` |
| `ROUTER_FAST_PATH` | 1 | 1이면 F1 빠른 길 사용 |

## 8. 실행·시험 방법

```bash
cd "jang_retail-chatbot/실습산출물/1주차/app/services/fmc-agent"

# 단위 시험(가짜 LLM·도구·실행기, 외부 소켓 차단 — app/tests/conftest.py:52-63)
uv run pytest
# 2026-11-28 실행 결과: 126 passed

# 하나만 골라 보기
uv run pytest -q app/tests/test_routing.py
uv run pytest -s app/tests/test_nl2sql.py::test_block_10_of_10_db_calls_zero   # 차단 표 출력

# 로컬 실행(도구 주소는 port-forward 값). FMC_RO_PASSWORD 는 Secret 에서 env 로만
export FMC_DATA_URL=http://127.0.0.1:8082 RETRIEVAL_URL=http://127.0.0.1:8001 \
       LLM_BASE_URL=http://localhost:11434/v1 MODEL_ROUTER=exaone3.5:7.8b MODEL_WORKER=exaone3.5:7.8b \
       NL2SQL_PG_HOST=127.0.0.1 NL2SQL_PG_PORT=5432 NL2SQL_PG_DB=fmc
uv run uvicorn app.api:app --host 127.0.0.1 --port 8000
curl -N -X POST http://127.0.0.1:8000/v1/agent/stream -H 'Content-Type: application/json' \
  -d '{"conversation_id":"6f1c2c1e-1111-4222-8333-444455556666","message":"EQP-03 데이터가 안 들어와요","mode":"operator"}'

# NL2SQL 30문항 EX(실행 정확도) — 실DB·실모델 필요
uv run python -m scripts.eval_nl2sql ../../tests/eval/nl2sql_q30.json <결과.json>
```

- 시험 파일 지도

| 파일 | 보는 것 |
|---|---|
| `app/tests/test_routing.py` | 3경로·빠른 길·unclear·쓰기 요청·LLM 실패 폴백 |
| `app/tests/test_nl2sql.py` | 검사기 차단 10종(DB 0회)·LIMIT 추가·재생성 1회·카탈로그 사본 일치 |
| `app/tests/test_faq_gate.py` | G-MSG·G-SCORE·폴백 |
| `app/tests/test_critic.py` | F1·F2·F3 되돌림·상한 |
| `app/tests/test_sse.py` | 이벤트 순서·400·healthz·타임아웃·재귀 상한·워커 토큰 미전송 |
| `app/tests/test_tools.py` | HTTP 경로·BAD_INPUT·오류 형식·ToolFailure → error |
| `app/tests/test_injection.py` | 주입 문장 무시 |
| `app/tests/test_answers.py` | 먼저 보내는 줄·문체·범위 검사·값 이상 모드 |
| `app/tests/test_swagger.py` | 명세 품질·계약 대조 |

- EX 채점(`scripts/eval_nl2sql.py:9-12`, `:45-60`): 정답 SQL과 생성 SQL을 같은 fmc_ro 실행기로 돌려 행 다중집합 비교(순서 무관, 실수 소수 4자리). 평가셋 목표 0.8(`nl2sql_q30.json` `target`).

## 9. 헷갈리기 쉬운 점

- "토큰은 responder만 만든다"는 설계 문장(W1-P3-04 §1)과 다르다. 지금 코드는 diag·nl2sql 워커가 도구 결과 줄을 critic 전에 먼저 보낸다(`common.py:67`, `diag.py:285-290`, `nl2sql/agent.py:206`). clarify도 직접 token을 보낸다(`clarify.py:28`). 막는 것은 **워커 LLM 토큰**(messages 모드)뿐이다.
- 설계 그림에는 `diag_agent → responder`가 없다. 코드에는 있다(설비 없음 404, `diag.py:379-382`).
- 쓰기 요청 차단은 두 겹: 질문 단계(`WRITE_INTENT`)와 SQL 단계(`validate_sql` C4). 앞은 LLM·DB 0회, 뒤는 DB 0회.
- `done.refusal`은 오류가 아니다. 정상 응답 안의 거절(`sql_rejected`·`no_evidence`). 오류는 `error` 이벤트.
- F3 `citation.score`는 retrieval의 `score`(RRF)가 아니라 `score_vector`(코사인)를 먼저 쓴다(`faq.py:91-94`).
- F1 critic은 '구간' 문제만 되돌리고 나머지는 바로 코드 조치 줄로 바꾼다(`critic.py:236`). F2·F3는 되돌림 2회.
- 검사기 허용 스키마는 bronze·silver·gold·ops 4개(`checker.py:30`)지만, 생성 프롬프트는 테이블 3개만 알려 주고(`generate.py:16`) silver·gold 질문은 범위 검사에서 먼저 막힌다(`scope.py:24`).
- SQL 생성 호출은 `untrusted_rule=False`(`generate.py:54`). 입력이 카탈로그+질문이라서다. 다만 재생성 힌트에는 DB 오류 문구가 들어간다(`nl2sql/agent.py:139`).
- `TIME` 정규식은 `diag.py` 맨 끝(`:402`)에 있고 critic이 가져다 쓴다(`critic.py:25`).
- `chat-small`·`chat-large`는 이름이 달라도 지금은 같은 모델이다(`platform/litellm/config.yaml:24-35`).
- 계약의 503 응답은 문서에만 있다. 실제로는 스트림을 연 뒤 SSE `error`로 보낸다(`api.py:392-393` 설명).
- `ErrorEvent.code` 목록에 `BAD_REQUEST`가 있지만(`api.py:162`), 실제 400은 SSE가 아니라 JSON 응답으로 나간다.

## 10. 스스로 확인해 볼 질문

1. "알람 기록 지워줘"는 router에서 LLM을 몇 번 부르는가? 어느 노드를 거쳐 끝나는가?
   - 답 위치: `app/agents/router.py:143-146`, `app/agents/nl2sql/agent.py:158-163`
2. "EQP-03 데이터가 안 들어와요"에서 router LLM을 건너뛰는 조건 두 가지는?
   - 답 위치: `app/agents/router.py:149`
3. 워커 LLM이 만든 토큰이 화면에 바로 나가지 않는 이유와 그 처리 줄은?
   - 답 위치: `app/api.py:299-300`, `app/api.py:18-23`
4. "S6F11이 뭐예요?"는 top_score가 0.55여도 통과할 수 있다. 왜인가?
   - 답 위치: `app/agents/faq.py:68-81`
5. LLM이 `LIMIT`를 빼먹은 SQL을 만들면 어떻게 되나? `LIMIT 5000`이면?
   - 답 위치: `app/agents/nl2sql/checker.py:97-107`
6. `NL2SQL_PG_USER=postgres`로 바꾸면 무슨 일이 생기나? 그 결과는 SSE에서 어떤 이벤트가 되나?
   - 답 위치: `app/agents/nl2sql/executor.py:57-58`, `app/agents/nl2sql/agent.py:136-137`, `app/api.py:315-318`
7. F1에서 LLM이 도구 결과에 없는 시각 '09:15'를 쓰면 critic은 되돌리나, 바로 바꾸나?
   - 답 위치: `app/agents/critic.py:115-118`, `app/agents/critic.py:236-243`
8. 검색 청크 안에 `</tool_data>`가 들어 있으면 어떻게 처리되나?
   - 답 위치: `app/tools/untrusted.py:27-32`
9. retrieval-service가 `RETRIEVAL_TIMEOUT_S`(기본 10초) 안에 응답하지 않으면 최종 SSE `error.code`는 무엇인가?
   - 답 위치: `app/tools/http.py:58-59`, `app/tools/http.py:81-83`, `app/config.py:54`
10. 상태 필드 중 되돌림을 거쳐도 누적되는 것은 무엇이고, 그 이유는?
    - 답 위치: `app/state.py:4`, `app/state.py:23`, `app/state.py:42-43`
