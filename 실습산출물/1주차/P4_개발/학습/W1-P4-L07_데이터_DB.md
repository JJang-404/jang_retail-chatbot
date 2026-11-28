# W1-P4-L07 데이터·DB 학습 가이드 — 스키마·인덱스·읽기 전용 계정·값 흐름

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L07 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 (갱신: 같은 날 W1-P3-06 Q — ops.alert VALUE 행 계통별) |
| 입력(근거) | `app/platform/data/postgres/V1__init.sql`·`V2__indexes.sql`·`grant_ro.sql`·`schema_catalog.json`, `app/services/chat-service/src/main/resources/db/migration/V1__init.sql`·`V2__message_executed_sql.sql`·`application.yaml`, `app/data/seed/seed_manifest.json`·`sql_examples.json`·`protocol_corpus.json`, `app/platform/data/es-index-kb.json`·`qdrant-kb.json`, `app/services/fmc-simulator/src/fmc_simulator/live_engine.py`·`live_main.py`, `app/services/fmc-tracer/src/fmc_tracer/db.py`·`load_job.py`·`replay.py`, `app/services/fmc-data/fmc_data/repo.py`·`judge_loop.py`·`alerts.py`·`monitor.py`·`service.py`·`path_engine.py`·`sql_exec.py`·`sql_checker.py`·`schema_browser.py`·`loader.py`·`config.py`·`main.py`, `P3_설계/W1-P3-02_데이터설계서.md`, `P3_설계/W1-P3-06_SQL예시.md`, `P4_개발/W1-P4-E2E_실연동.md` |
| 상태 | 초안 |

> 경로 표기: `app/…` = `jang_retail-chatbot/실습산출물/1주차/app/…`. 줄 번호는 2026-11-28 작업 폴더 기준(`grep -n`·`cat -n`으로 확인).
> 요구·결정 정본은 옮겨 적지 않는다 — [`산출물/sdd/`](../../../../../산출물/sdd/INDEX.md), 저장소 구성 FC-12는 [`fmc_architecture.md`](../../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md), 요구·AC는 [`fmc_feature_spec.md`](../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md).

---

## 1. 한 줄 요약

- 설비 값은 시뮬레이터가 만들어 **`bronze.trace`·`bronze.heartbeat`에 추가만** 하고, fmc-data 판정 루프가 그것을 읽어 **`ops.alert`에 상태가 바뀐 순간만** 적는다. 화면은 fmc-data 조회 API로 이 두 층을 본다. 사용자가 치는 SQL은 **검사기 + `fmc_ro` 계정 + 읽기 전용 트랜잭션·5초 제한**을 모두 지나야 한다.

---

## 2. 용어 풀이

| 용어 | 한 줄 풀이 |
|---|---|
| 스키마(schema) | DB 안의 폴더. 테이블을 묶는 이름공간. 예: `bronze.trace` = `bronze` 폴더의 `trace` 표 |
| 메달리온(medallion) | 데이터를 층으로 나누는 방식. 아래 표 참조 |
| Bronze(브론즈) | 받은 원본을 **고치지 않고** 그대로 쌓는 층. 원 레코드는 `record`(jsonb)에 통째로 둔다 |
| Silver(실버) | 형식을 통일·정리한 층(예: Lot·Wafer·Step을 칼럼으로 승격). **지금은 스키마 이름만 있고 테이블 0개** |
| Gold(골드) | 알람·지표처럼 바로 쓰는 요약 층. **지금은 스키마 이름만 있고 테이블 0개** |
| ops | 운영 기록 층. 지금은 상태 전이 알람 `ops.alert` 하나 |
| run_id | "어느 실행에서 들어온 행인가"를 나누는 이름. `live`(실시간), `fmc-load`(적재 Job), `e2e-sample`(실연동 재생) 등 |
| collect_id | 수집 건 ID. `설비:수집기:일련번호12자리`(예 `EQP-07:COL-01:000000000005`). 중복 적재를 막는 키 |
| heartbeat | 구간(장비 PC·통신·수집기)이 살아 있다는 주기 신호 |
| 멱등(idempotent) | 같은 입력을 여러 번 넣어도 결과가 같음. 여기서는 `ON CONFLICT … DO NOTHING` |
| 식 인덱스 | 칼럼이 아니라 식(`record->>'sensor_name'`) 결과로 만든 인덱스. 쿼리의 식이 글자까지 같아야 쓰인다 |
| CONCURRENTLY | 쓰기를 막지 않고 인덱스를 만드는 옵션. 트랜잭션 블록 안에서는 못 쓴다 |
| Flyway | Java 서비스가 기동할 때 `V1__…sql`, `V2__…sql`을 순서대로 적용하는 도구 |

### 메달리온 층 — 이 저장소에서 실제로 있는 것

| 층 | 뜻 | 이 저장소 | 근거 |
|---|---|---|---|
| bronze | 원본 그대로, 추가만 | `bronze.trace`, `bronze.heartbeat` | `V1__init.sql:22-48` |
| silver | 형식 통일 | 스키마만(테이블 없음, 갭 G-1) | `V1__init.sql:61-65` |
| gold | 알람·지표 | 스키마만(테이블 없음, 갭 G-1) | `V1__init.sql:61-65` |
| ops | 운영 기록 | `ops.alert`(경로 알람 + 값 알람) | `V1__init.sql:50-59` |
| chat | 대화 저장(메달리온 밖) | `chat.conversation`·`message`·`feedback` | `V1__init.sql:70-103` |

- "gold = 알람"이라고 생각하기 쉽지만, **실제 알람은 `ops.alert`에 있다.** gold에는 아직 아무 표도 없다.
- Silver 요약 테이블을 지금 만들지 않은 이유: [`W1-P3-06_SQL예시.md` §6-4](../../P3_설계/W1-P3-06_SQL예시.md).

---

## 3. 구조

### 3-1. 파일 트리

```text
app/
├─ platform/data/
│  ├─ postgres/
│  │  ├─ V1__init.sql          스키마 5개 + 테이블 6개(bronze 2·ops 1·chat 3)
│  │  ├─ V2__indexes.sql       조회용 인덱스 8개(CONCURRENTLY)
│  │  ├─ grant_ro.sql          읽기 전용 역할 fmc_ro
│  │  └─ schema_catalog.json   NL2SQL 프롬프트용 표·칼럼 설명(chat 제외)
│  ├─ es-index-kb.json         ES 색인 fmc-kb-v1(별칭 fmc-kb) 정의
│  └─ qdrant-kb.json           Qdrant 컬렉션 fmc_kb_v1(별칭 fmc-kb) 정의
├─ data/seed/
│  ├─ seed_manifest.json       시드 목록(시뮬레이터 샘플을 가리킴, seed 42)
│  ├─ sql_examples.json        회색 예시 45개(SQL 29 + 질문 16)
│  └─ protocol_corpus.json     공개 프로토콜 문서 요약 청크 27개
└─ services/
   ├─ chat-service/src/main/resources/db/migration/
   │  ├─ V1__init.sql          chat 구간 복사본(Flyway)
   │  └─ V2__message_executed_sql.sql   chat.message.executed_sql 추가
   ├─ fmc-simulator/…/live_engine.py·live_main.py    값 생성 + Bronze 직접 적재(run_id live)
   ├─ fmc-tracer/…/db.py·load_job.py·replay.py       DDL 원본·배치 적재
   └─ fmc-data/fmc_data/…                            판정·알람 쓰기·조회·SQL 창
```

### 3-2. 스키마별 테이블

| 스키마 | 테이블 | PK | FK | 핵심 칼럼 | 정의 |
|---|---|---|---|---|---|
| bronze | `trace` | (`run_id`, `collect_id`) | 없음 | `equipment_id`, `svid`(센서 ID), `value`(null = 결측), `event_ts`(설비 시계), `received_ts`(수집기 시계), `ingested_ts`(적재 시각), `record`(jsonb 원본) | `V1__init.sql:22-33` |
| bronze | `heartbeat` | (`run_id`, `collect_id`) | 없음 | `equipment_id`, `hop_id`(구간), `hb_kind`, `expected_interval_s`(기대 주기), `received_ts`, `ingested_ts`, `record` | `V1__init.sql:36-47` |
| ops | `alert` | `alert_id`(bigserial) | 없음 | `run_id`, `at_ts`(판정 시각), `equipment_id`, `hop_id`(null 가능), `from_state`, `to_state`, `message` | `V1__init.sql:50-59` |
| silver | (없음) | — | — | — | `V1__init.sql:64` |
| gold | (없음) | — | — | — | `V1__init.sql:65` |
| chat | `conversation` | `conversation_id`(UUID) | 없음 | `mode`(`operator`만), `title`, `created_at`, `updated_at` | `V1__init.sql:72-78` |
| chat | `message` | `message_id`(UUID) | `conversation_id` → `chat.conversation` (ON DELETE CASCADE) | `role`(user·assistant), `content`, `citations`(jsonb), `route`(text[]), `needs_review`, `request_id`, `ttft_ms`, `total_ms`, (V2) `executed_sql` | `V1__init.sql:81-93`, chat-service `V2__message_executed_sql.sql:8` |
| chat | `feedback` | `message_id`(UUID, PK 겸 FK) | `message_id` → `chat.message` (ON DELETE CASCADE) | `rating`(up·down), `reason`, `updated_at` | `V1__init.sql:97-102` |

- **실제 FK는 chat 스키마에만 있다.** bronze·ops 사이 관계는 "논리 관계"뿐이다(`schema_catalog.json:107-111`).
- Lot·Wafer·Recipe·Step·센서 이름은 칼럼이 아니라 `record` 안에 있다. 읽을 때 `record->>'wafer_id'`, 숫자 비교는 `(record->>'step_no')::int`(`schema_catalog.json:36` 이하 `jsonb_keys`).

### 3-3. chat 테이블은 어느 스키마에, 누가 만드나

| 누가 | 파일 | 방식 |
|---|---|---|
| 플랫폼 스크립트 | `app/platform/data/postgres/V1__init.sql:70-103` | `apply-schemas.sh`가 psql로 적용 |
| chat-service | `…/db/migration/V1__init.sql:14-47`(같은 내용 복사) + `V2__message_executed_sql.sql:8` | Flyway. `default-schema: chat`, `schemas: chat`, `baseline-on-migrate: true`, `baseline-version: "0"`(`application.yaml:30-36`). 이력 표는 `chat.flyway_schema_history`(`application.yaml:25`) |

- 둘 다 `IF NOT EXISTS`라 어느 쪽이 먼저 돌아도 깨지지 않는다(chat-service `V1__init.sql:6-7`).
- chat-service 접속 계정 기본값은 `postgres`(`application.yaml:19`). `fmc_ro`는 chat을 못 읽는다(`grant_ro.sql:55-56`).

---

## 4. 구조도 (Mermaid)

### 4-1. ERD

```mermaid
erDiagram
    BRONZE_TRACE {
        text run_id PK
        text collect_id PK
        text equipment_id
        int svid
        float8 value
        timestamptz event_ts
        timestamptz received_ts
        timestamptz ingested_ts
        jsonb record
    }
    BRONZE_HEARTBEAT {
        text run_id PK
        text collect_id PK
        text equipment_id
        text hop_id
        text hb_kind
        float8 expected_interval_s
        timestamptz received_ts
        timestamptz ingested_ts
        jsonb record
    }
    OPS_ALERT {
        bigint alert_id PK
        text run_id
        timestamptz at_ts
        text equipment_id
        text hop_id
        text from_state
        text to_state
        text message
    }
    CHAT_CONVERSATION {
        uuid conversation_id PK
        varchar mode
        varchar title
        timestamptz created_at
        timestamptz updated_at
    }
    CHAT_MESSAGE {
        uuid message_id PK
        uuid conversation_id FK
        varchar role
        text content
        jsonb citations
        text_array route
        boolean needs_review
        varchar request_id
        int ttft_ms
        int total_ms
        text executed_sql
        timestamptz created_at
    }
    CHAT_FEEDBACK {
        uuid message_id PK, FK
        varchar rating
        varchar reason
        timestamptz updated_at
    }
    BRONZE_TRACE }o..o{ BRONZE_HEARTBEAT : "논리: equipment_id"
    OPS_ALERT }o..o{ BRONZE_HEARTBEAT : "논리: equipment_id, hop_id"
    BRONZE_TRACE }o..o{ OPS_ALERT : "같은 run_id 이름공간"
    CHAT_CONVERSATION ||--o{ CHAT_MESSAGE : "FK conversation_id"
    CHAT_MESSAGE ||--o| CHAT_FEEDBACK : "FK message_id"
```

- 점선 = 외래 키 없는 논리 관계(`schema_catalog.json:107-111`). 실선 = 실제 FK(`V1__init.sql:83`, `:98`).
- `executed_sql`은 플랫폼 V1에는 없고 chat-service Flyway V2가 더한다.

### 4-2. 값 흐름 — 실시간(run_id `live`)

```mermaid
sequenceDiagram
    autonumber
    participant SIM as fmc-live :8090<br/>(live_engine·live_main)
    participant PG as PostgreSQL<br/>bronze·ops
    participant LOOP as fmc-data 판정 루프<br/>(judge_loop, 5초)
    participant API as fmc-data 조회 API :8082
    participant GW as api-gateway :18080
    participant WEB as fmc-web :5183

    loop 1초마다(tick)
        SIM->>SIM: advance(now) — 웨이퍼·heartbeat 생성, 끊김이면 스풀·버림
        SIM->>PG: INSERT bronze.trace / bronze.heartbeat<br/>run_id='live', ON CONFLICT DO NOTHING
    end
    loop 5초마다
        LOOP->>SIM: GET /demo/state (주입 정답, KPI용)
        LOOP->>PG: SELECT 새 행(ingested_ts > 직전) — hb_rows·stage_rows·value_rows
        LOOP->>LOOP: 경로 판정 + 값 판정(DEP 평균·5σ·4σ·EWMA)
        LOOP->>PG: 상태가 바뀌었을 때만 INSERT ops.alert
        LOOP->>API: publish_snapshot (메모리 스냅숏 게시)
    end
    WEB->>GW: GET /api/fmc/line/summary · /equipment …
    GW->>API: /api/fmc/** 그대로 전달
    API->>PG: latest_trace·count_alerts·last_alert_states 등 조회
    API-->>WEB: 장비 8대 상태·마지막 수신 경과·알람 건수
```

- **시뮬레이터 → fmc-data 사이에 HTTP로 값이 오가지 않는다.** 값은 DB(Bronze)를 거쳐 간다. HTTP `GET /demo/state`는 "지금 무엇을 주입했나"(KPI 정답)만 읽는다(`judge_loop.py:342-351`, `live_main.py:275-281`).
- JSONL 파일은 아래 배치 경로에서만 쓴다.

### 4-3. 값 흐름 — 배치(JSONL 재생)

```mermaid
flowchart LR
    A["fmc-sim<br/>config/sample.yaml seed 42"] --> B["JSONL 파일<br/>trace.jsonl · heartbeat.jsonl<br/>events.jsonl · manifest.json"]
    B --> C["fmc-validate<br/>계약 v0.2 검사"]
    C -->|통과| D["fmc-load Job<br/>fmc_tracer.load_job<br/>run_id fmc-load, 2회 재생"]
    C -->|통과| E["fmc_data.loader<br/>run_id e2e-sample 등"]
    D --> F[("bronze.trace<br/>bronze.heartbeat")]
    E --> F
    E --> G[("ops.alert")]
    B -. "events.jsonl는 테이블 없음(G-2)" .-> X["적재 안 함"]
```

- `fmc-load` Job은 적재만 한다. 알람은 쓰지 않는다(`load_job.py:6-9`).
- `fmc_data.loader`는 적재 + 판정 + 알람까지 한다(`loader.py:1-9`).
- `events.jsonl`은 `pg_table: null`(`seed_manifest.json:113` 이하 `files`) — 넣을 표가 없다.

---

## 5. 핵심 내용 (`파일:줄`)

### 5-1. 인덱스 — V1 기본 + V2 추가

| 인덱스 | 대상(칼럼) | 무엇을 빠르게 하나 — 실제 쿼리 | 정의 |
|---|---|---|---|
| PK `trace` | (`run_id`, `collect_id`) | 중복 적재 차단(`ON CONFLICT (run_id, collect_id)`) — `db.py:96-102`, `live_main.py:47-49`, `repo.py:353-358` | `V1__init.sql:32` |
| PK `heartbeat` | (`run_id`, `collect_id`) | 같은 이유 — `db.py:104-110` | `V1__init.sql:46` |
| `trace_eq_recv` | `bronze.trace`(`equipment_id`, `received_ts`) | 설비별 최근 trace. 주석상 `latest_trace`·`latest_samples`가 기대는 인덱스 — `repo.py:195-228` | `V1__init.sql:34` |
| `hb_eq_hop_recv` | `bronze.heartbeat`(`equipment_id`, `hop_id`, `received_ts`) | 구간별 마지막 생존 신호 — `db.py:120-122` | `V1__init.sql:48` |
| ① `trace_run_eq_svid_evt` | (`run_id`, `equipment_id`, `svid`, `event_ts`) | 센서 하나 시계열: `wafers`·`wafer_points`(`svid = %s`) — `repo.py:259-281`, SQL-07·08 | `V2__indexes.sql:20-21` |
| ② `trace_run_sensor_step_recv` | (`run_id`, `record->>'sensor_name'`, `record->>'step_id'`, `received_ts`) | 센서 이름 + Step 조건 예시(SQL-12~22·27·29). 식이 글자까지 같아야 쓰인다 | `V2__indexes.sql:26-27` |
| ③ `trace_run_wafer` | (`run_id`, `record->>'wafer_id'`) | `wafer_id = ANY(…)` — `repo.py:279`, `repo.py:289` | `V2__indexes.sql:30-31` |
| ④ `trace_run_recv` | (`run_id`, `received_ts`) | "최근 N분" 예시, fmc-live 보존 삭제 `received_ts < now()-…`(`live_main.py:158`), `latest_trace`(`repo.py:216`) | `V2__indexes.sql:35-36` |
| ⑤ `trace_run_ingest` | (`run_id`, `ingested_ts`) | `run_anchor`·`max_ingested`(`repo.py:135-143`), `stage_rows`(`repo.py:252-257`) | `V2__indexes.sql:40-41` |
| ⑥ `hb_run_eq_hop_recv` | heartbeat(`run_id`, `equipment_id`, `hop_id`, `received_ts`) | 구간별 생존 신호 예시(SQL-02·04·05) | `V2__indexes.sql:45-46` |
| ⑦ `hb_run_ingest` | heartbeat(`run_id`, `ingested_ts`) | `hb_rows`(`ingested_ts > after`, `repo.py:238-245`), `run_anchor` | `V2__indexes.sql:48-49` |
| ⑧ `alert_run_at` | `ops.alert`(`run_id`, `at_ts`) | `count_alerts`(`repo.py:308-309`), `alerts`(`repo.py:319-334`) | `V2__indexes.sql:53-54` |
| chat 4개 | `idx_conversation_updated`·`idx_message_conversation_time`·`idx_message_request_id`·`idx_feedback_rating_time` | 최근 대화·대화 이력·요청 ID 추적·피드백 집계 | `V1__init.sql:79`, `:94-95`, `:103` |

- V2는 끝에 `ANALYZE`(`V2__indexes.sql:58-60`)와 INVALID 인덱스 점검(`V2__indexes.sql:63-75`)을 한다.
- 왜 V2가 생겼나: `live`가 60분 보존으로 약 17만 행이 되자 대부분 조회가 전체 훑기였다(`V2__indexes.sql:3-5`). 측정은 [`W1-P3-06_SQL예시.md` §6](../../P3_설계/W1-P3-06_SQL예시.md).

### 5-2. run_id·heartbeat·마지막 수신 시각은 어느 칼럼인가

| 알고 싶은 것 | 칼럼 | 코드 |
|---|---|---|
| 어느 실행의 행인가 | `bronze.trace.run_id`, `bronze.heartbeat.run_id`, `ops.alert.run_id` | 실시간 기본값 `live`(`live_main.py:329`), Job `fmc-load`(`fmc-load.yaml:42`) |
| 조회가 쓸 run_id | 요청 값 → `FMC_RUN_ID` → 가장 최근 적재 실행 | `service.py:92-93`, `repo.py:131-133`(heartbeat의 `max(ingested_ts)` 기준) |
| 구간 생존 신호 | `bronze.heartbeat` 한 행 = 구간 한 번 신호. `hop_id`·`hb_kind`·`expected_interval_s` | `live_engine.py:505-506` |
| 구간의 마지막 수신 | 판정 시각 t까지 적재된(`ingested_ts ≤ t`) 행의 `max(received_ts)` | `path_engine.py:7-8`, `db.py:120-122` |
| Bronze 단계 생존 | `bronze.trace.ingested_ts`의 최댓값(Bronze는 heartbeat를 따로 내지 않음) | `live_engine.py:23`, `path_engine.py:137-138`, `db.py:127-128` |
| 화면 "마지막 수신 경과" | `max(최근 trace의 received_ts, 장비 구간 last_seen)` → `last_rx_age_s` | `monitor.py:175-181` |
| 알람 시각 | `ops.alert.at_ts`(판정 시각) | `judge_loop.py:146-151` |

- 시각 3종 구분: `event_ts` = 값이 생긴 시각(설비 시계), `received_ts` = 수집기가 받은 시각(끊김·지연 판정용), `ingested_ts` = DB에 넣은 시각(`schema_catalog.json:30-32`).

### 5-3. 값 생성 → 적재

| 단계 | 내용 | 코드 |
|---|---|---|
| 생성 | `advance(now_ms)`: 웨이퍼·heartbeat를 만들어 대기열에 넣고, 수신 시각이 지난 것을 꺼냄 | `live_engine.py:574-607` |
| 끊김 | 끊긴 구간을 지나는 trace는 스풀에 쌓고, heartbeat는 버림 | `live_engine.py:595-600` |
| 지연 | 통신 구간을 지나는 레코드의 수신을 늦춤 | `live_engine.py:601-605` |
| 레코드 모양 | `collect_id`·`event_ts`·`sent_ts`·`received_ts`를 붙임. 스풀 재전송이면 `spooled`·`spool_delay_s` 추가 | `live_engine.py:508-528` |
| 적재(실시간) | `executemany` INSERT, 실패하면 backlog에 두고 다음 주기 재시도 | `live_main.py:109-150` |
| 재시작 | 같은 run_id의 마지막 일련번호부터 이어 매김 | `live_main.py:81-100` |
| 보존 삭제 | run_id `live`만, `received_ts`가 보존 분보다 오래된 행 삭제(Bronze "추가만"의 예외) | `live_main.py:152-166`, 설명 `live_main.py:7-8` |
| 적재(배치 Job) | 수신 시각 순 5초 묶음으로 `db.load`, 지우지 않고 2회 재생 | `load_job.py:33-48`, `:51-80` |
| 적재(트레이서 재생) | 시작 때 같은 run_id 행 삭제(`reset_run`) 후 적재·판정 | `replay.py:86-87`, `db.py:82-87` |

### 5-4. 판정 → 알람 쓰기

| 단계 | 내용 | 코드 |
|---|---|---|
| 상태 복원 | 루프 시작 때 `(설비, 구간)`별, **[최근 변경 Q]** VALUE는 `(설비, 계통)`별 마지막 알람 행으로 상태를 되살림 | `judge_loop.py:133-145`, `repo.py:311-317`, `alerts.py:125` `value_states` |
| 한 주기 | 경로 스냅숏 → 전이 행 → 값 판정 → `insert_alerts` → 스냅숏 게시 | `judge_loop.py:139-158` |
| 경로 알람 행 | 원인 구간이 바뀔 때만. `hop_id`를 늘 채우고 상태는 `ok`·`delayed`·`down` | `alerts.py:20-38`, 설명 `alerts.py:3-9` |
| 값 알람 행 **[최근 변경(W1-P3-06 Q·R, 2026-11-28)]** | `hop_id='VALUE'`, 상태 `ok`↔`anomaly`. **센서 계통(rf·gas·thermal·vacuum·oes)마다 따로** 전이 1행(한 장비에 계통 2개가 이상이면 VALUE 행 2개, 복귀도 계통별). `message`는 JSON `{"kind":"value","group":계통,"text":…,"items":7항목 + group·since·affected_wafers}` — `group`을 맨 앞에 둬서 마지막 행을 계통별로 고른다. 0.2.0 행(group 없음)은 대표 센서의 계통으로 읽는다 | `alerts.py:57-82`, `judge_loop.py:269-274` |
| 조회 때 풀기 | `hop_id='VALUE'`면 JSON을 풀어 `value_anomaly`(`group` 포함)로 돌려줌 | `alerts.py:86-122` |
| 쓰기 경로는 2개뿐 | Bronze 추가, `ops.alert` 쓰기. HTTP 조회 API는 DB에 쓰지 않음 | `repo.py:4-6` |

### 5-5. 조회 API (화면이 부르는 것)

| 경로 | 쓰는 저장소 함수(예) | 코드 |
|---|---|---|
| `GET /api/fmc/line/summary` | 스냅숏 + `count_alerts` | `main.py:193`, `monitor.py:201` |
| `GET /api/fmc/equipment` | `latest_trace`, `last_alert_states` | `main.py:198`, `monitor.py:144-187` |
| `GET /api/fmc/equipment/{id}/snapshot` | `latest_samples` | `main.py:203`, `repo.py:220-228` |
| `GET /api/fmc/equipment/{id}/trend` | `wafers`, `wafer_points`, `step_bounds` | `main.py:213`, `monitor.py:370` |
| `GET /api/fmc/alerts` | `alerts` | `main.py:267`, `repo.py:319-334` |
| `POST /api/fmc/sql` | `ReadOnlySql.run`(fmc_ro) | `main.py:242`, `sql_exec.py:85-114` |
| `GET /api/fmc/sql/examples` | `sql_examples.json` 읽기 | `main.py:247-250`, `config.py:51` |
| `GET /api/fmc/schema/**` | 스키마 브라우저(fmc_ro) | `main.py:255`, `schema_browser.py:3-9` |

### 5-6. 읽기 전용 계정 `fmc_ro`

| 항목 | 내용 | 코드 |
|---|---|---|
| 역할 생성 | LOGIN, 슈퍼유저·DB 생성·역할 생성·복제·RLS 우회 없음 | `grant_ro.sql:17-23` |
| 비밀번호 | 환경 변수 `FMC_RO_PASSWORD`를 psql `\getenv`로만 읽음. 없으면 비밀번호 없이 둠 | `grant_ro.sql:26-34` |
| 역할 기본값 | `default_transaction_read_only = on`, `statement_timeout = '5s'`, `idle_in_transaction_session_timeout = '30s'`, 접속 10개 제한 | `grant_ro.sql:37-40` |
| 허용 | 현재 DB `CONNECT`, bronze·silver·gold·ops `USAGE` + 모든 표 `SELECT` + 앞으로 만들 표에도 `SELECT` | `grant_ro.sql:43-52` |
| 금지 | chat 전부, 허용 스키마의 `CREATE`·쓰기 권한·시퀀스, public `CREATE` | `grant_ro.sql:55-61` |

#### 쓰기 차단 — 실제 코드 기준 층

| 층 | 무엇을 막나 | 코드 |
|---|---|---|
| 1. SQL 검사기 | SELECT 1문장만(C2·C3), 쓰기·DDL 노드 금지(C4), 허용 스키마 4개 밖 금지(C5), 위험 함수 금지(C6), LIMIT ≤ 1,000(없으면 붙임, C7). 걸리면 **DB에 접속도 안 함** | `sql_checker.py:63-117`, `sql_exec.py:86-88` |
| 2. 계정 `fmc_ro` | 계정을 코드에서 고정(DSN에 다른 계정이 있어도 덮어씀), 권한은 SELECT뿐 | `sql_exec.py:36`, `:69-76`, `grant_ro.sql:50-61` |
| 3. 트랜잭션·시간 | 접속 옵션 `default_transaction_read_only=on`·`statement_timeout=5000`, 첫 문장 `SET TRANSACTION READ ONLY`, `current_user = fmc_ro` 확인, 늘 ROLLBACK, 1,001행까지만 가져옴 | `sql_exec.py:94-102`, `:116-118` |

- `grant_ro.sql:6`도 역할 기본값은 "보조 안전장치(코드 검사기를 대신하지 않음)"라고 적는다.
- 스키마 브라우저는 카탈로그 조회(`information_schema`)만 검사기를 건너뛰는 `_trusted`로 부른다. 고정 SQL + 매개변수, 같은 fmc_ro·읽기 전용·5초·ROLLBACK(`schema_browser.py:17-18`, `:217-227`).
- fmc-data 일반 조회 연결도 `statement_timeout`을 건다(기본 5000 ms, `repo.py:84-93`). 이 연결은 fmc_ro가 아니라 `FMC_PG_DSN` 계정이다.

### 5-7. 시드·평가·검색 색인

| 파일 | 내용 | 근거 |
|---|---|---|
| `seed_manifest.json` | 설비 데이터는 복사하지 않고 시뮬레이터 샘플을 가리킴(seed 42, 2026-01-05 00:00~00:06:55 UTC). 이상 8종 A01~A08, 파일 4개와 행 수·sha256 | `seed_manifest.json:2-12`, `:47`, `:113` |
| `sql_examples.json` | 45개 = `kind: sql` 29(SQL-01~29) + `kind: question` 16(Q-01~16). 필드 `id·kind·category·title·text·purpose·practice_note` | `sql_examples.json:12`(SQL-02) 등, 화면 원천 `config.py:28` |
| `protocol_corpus.json` | 공개 자료 요약 청크 27개(문서 16, 강의 자료 0). 필드 `chunk_id·doc_id·title·section·body·msg_id·tags·source_url·license…` | `seed_manifest.json:147` 이하 |
| `es-index-kb.json` | 색인 `fmc-kb-v1`, 별칭 `fmc-kb`. `dynamic: strict`. 한국어 분석기 `ko_text`(nori), 메시지 번호용 `std_lower`, `msg_id`는 대문자 정규화 keyword | `es-index-kb.json:3-5`, `:23-38`, `:51`, `:82-85` |
| `qdrant-kb.json` | 컬렉션 `fmc_kb_v1`, 별칭 `fmc-kb`, 벡터 1024차원·Cosine, payload 인덱스 7개 | `qdrant-kb.json:3-10`, `:12-20`, `:21-25` |
| `schema_catalog.json` | NL2SQL 프롬프트용. 허용 스키마 4개, 거부 chat·public, 제한(1문장·1,000행·5초), 시간 규칙, 표·칼럼·jsonb 키, 아직 답 못 하는 질문 | `schema_catalog.json:7-14`, `:15`, `:112` |

---

## 6. 실행·확인 명령 (읽기 전용)

> 실행 전제: `dev-up.sh`가 PG를 `127.0.0.1:15432`로 포트포워드한 상태. 비밀번호는 환경 변수 `PGPASSWORD`로만 준다(값을 명령줄·문서에 쓰지 않는다). 아래는 모두 SELECT다.

```bash
# 스키마·테이블 목록
psql -h 127.0.0.1 -p 15432 -U postgres -d fmc -c "\dt bronze.*" -c "\dt ops.*" -c "\dt chat.*"
# V2 인덱스가 다 VALID 인가
psql -h 127.0.0.1 -p 15432 -U postgres -d fmc -c \
 "select c.relname, i.indisvalid from pg_index i join pg_class c on c.oid=i.indexrelid where c.relname like 'trace_run%' or c.relname like 'hb_run%' or c.relname='alert_run_at'"
# run_id 별 행 수·마지막 수신 (sql_examples SQL-01 과 같은 모양)
psql -h 127.0.0.1 -p 15432 -U postgres -d fmc -c \
 "select run_id, count(*), max(received_ts) from bronze.trace group by run_id order by 3 desc"
# 최근 알람 10건 (값 알람은 hop_id='VALUE' — 계통마다 1행, message JSON에 group)
psql -h 127.0.0.1 -p 15432 -U postgres -d fmc -c \
 "select at_ts, equipment_id, hop_id, from_state, to_state from ops.alert where run_id='live' order by at_ts desc limit 10"
# 인덱스를 타는지 보기 — 식이 글자까지 같아야 ②번 인덱스가 쓰인다
psql -h 127.0.0.1 -p 15432 -U postgres -d fmc -c \
 "explain select count(*) from bronze.trace where run_id='live' and record->>'sensor_name'='HTR_OUT' and record->>'step_id'='DEP'"
```

- 화면 쪽 확인: `curl -s http://127.0.0.1:18080/api/fmc/line/summary`, `curl -s http://127.0.0.1:18080/api/fmc/alerts`.
- 검사기만 단위로 보기(DB 불필요): `cd app/services/fmc-data && uv run pytest -q tests/test_sql.py`.
- `fmc_ro` 쓰기 거부 실측은 `app/scripts/verify-infra.sh:98-105`가 한다(L08 가이드 참조).

---

## 7. 헷갈리기 쉬운 점

| # | 헷갈리는 점 | 실제 | 근거 |
|---|---|---|---|
| 1 | "시뮬레이터가 HTTP로 fmc-data에 값을 보낸다" | 값은 DB(Bronze)로만 간다. HTTP `/demo/state`는 주입 정답(KPI)만 | `live_main.py:1-4`, `judge_loop.py:342-351` |
| 2 | "gold에 알람이 있다" | silver·gold는 스키마만. 알람은 `ops.alert` | `V1__init.sql:61-65` |
| 3 | `ops.alert.hop_id`·`from_state` 형식 | 카탈로그는 "복귀 알람은 hop_id null, from_state `구간:상태`"(트레이서 방식)라고 적지만, fmc-data는 hop_id를 늘 채우고 상태 값만 쓰며 `hop_id='VALUE'`·`anomaly`도 쓴다. 어느 쓰기 주체의 행이냐에 따라 형식이 다르다 | `schema_catalog.json:96-98` ↔ `alerts.py:9`, `:62-63`, `replay.py:152-154` |
| 4 | PK가 `collect_id` 하나다 | PK는 `(run_id, collect_id)`. 다른 run_id면 같은 collect_id도 들어간다 | `V1__init.sql:32`, `db.py:6-7` |
| 5 | 중복 점검 SQL | `load_job.py`·`verify-infra.sh`의 중복 점검은 run_id 조건 없이 `collect_id`만 묶는다. 같은 샘플을 다른 run_id(`fmc-load`·`e2e-sample`)로 넣으면 중복으로 셀 수 있다 | `load_job.py:27-30`, `verify-infra.sh:96`, `W1-P4-E2E_실연동.md:117` |
| 6 | "Bronze는 절대 안 지운다" | `live`만 60분 보존 삭제, 트레이서 재생·`--reset`은 같은 run_id를 지운다(시험용) | `live_main.py:152-166`, `db.py:82-87` |
| 7 | V1 머리말 "Flyway를 쓰면 fmc-data 기동 시 같은 파일을 적용" | fmc-data에는 Flyway가 없다. Flyway는 chat-service가 chat 스키마에만 쓴다. bronze·ops는 `apply-schemas.sh`(psql)와 트레이서 `ensure_schema`가 만든다 | `V1__init.sql:15`, `application.yaml:30-36`, `load_job.py:62` |
| 8 | 데이터설계서 "ops.alert에는 인덱스가 없다" | V2에서 `alert_run_at`이 생겼다. 설계서 §2.2는 V1 시점 기록 | `W1-P3-02_데이터설계서.md:112` ↔ `V2__indexes.sql:53-54` |
| 9 | fmc-data 주석의 인덱스 이름 | `repo.py`·`schema_browser.py` 주석은 V1 `trace_eq_recv`를 탄다고 적지만 쿼리는 `run_id`도 거르고 V2에 `trace_run_recv`가 있다. 실제로 어느 쪽을 타는지는 `EXPLAIN`으로 본다 | `repo.py:195`, `schema_browser.py:58`, `V2__indexes.sql:35-36` |
| 10 | `executed_sql` 칼럼 | 플랫폼 V1에는 없고 chat-service Flyway V2만 더한다 | chat-service `V2__message_executed_sql.sql:4` |
| 11 | 기본 DSN 포트 55432 | 코드 기본값(로컬 시험 컨테이너)일 뿐. 실연동은 `FMC_PG_DSN`으로 15432를 준다 | `db.py:19`, `config.py:5`, `dev-up.sh:50` |
| 12 | `event_ts`로 끊김을 본다 | 끊김·지연은 `received_ts`, 값 발생 시점은 `event_ts`. 스풀 재전송 행은 `event_ts`는 옛 값, `received_ts`는 늦은 값 | `schema_catalog.json:15` 이하 `time_rules`, `live_engine.py:12-14` |

---

## 8. 스스로 확인해 볼 질문

1. `bronze.trace`의 PK가 `collect_id` 하나가 아니라 `(run_id, collect_id)`인 이유는? → `db.py:6-7`
2. 화면의 "마지막 수신 경과"는 어떤 두 시각 중 큰 값으로 계산하나? → `monitor.py:175-181`
3. 판정 루프가 재시작해도 같은 알람을 다시 쓰지 않는 방법은? → `judge_loop.py:124-137`, `repo.py:311-317`
4. 값 이상 알람 7항목은 어느 칼럼에 어떤 형식으로 들어가나? → `alerts.py:55-75`
5. `fmc_ro`가 `begin read write; delete …`로 우회하려 하면 어디서 막히나? → `grant_ro.sql:58-59`, `verify-infra.sh:102-103`
6. SQL 창에 LIMIT 없이 SELECT를 보내면 실제로 실행되는 SQL은? → `sql_checker.py:103-107`, `sql_exec.py:112-114`
7. `record->>'sensor_name'` 대신 `record->'sensor_name'`으로 조건을 걸면 ②번 인덱스를 쓸 수 있나? → `V2__indexes.sql:24-27`
8. `events.jsonl`이 DB에 안 들어가는 이유와 그 갭 번호는? → `seed_manifest.json:113` 이하, `repo.py:348`, `W1-P3-02_데이터설계서.md:234`
9. `FMC_RUN_ID`를 비우면 조회 API는 어떤 run_id를 고르고, 왜 E2E에서 문제가 됐나? → `service.py:92-93`, `repo.py:131-133`, `W1-P4-E2E_실연동.md:113`
10. fmc-live가 DB 끊김 동안 만든 레코드는 어떻게 되나? → `live_main.py:109-150`
