-- =====================================================================
-- FMC V1__init.sql  (W1-P3-02 데이터 설계 · FC-12 PostgreSQL)
-- 스키마: bronze(원본, 추가만) · ops(구간 상태 전이 알람) · chat(대화 저장)
--         silver · gold 는 이름만 만든다(테이블 없음 — 정본 FC-12 "이후", 갭 G-1)
--
-- 출처(J-6: 복사 후 수정)
--   · bronze · ops  = 산출물/services/fmc-tracer/src/fmc_tracer/db.py 의 DDL 문자열을 글자 그대로 옮김
--                     (CREATE ... IF NOT EXISTS 유지 — 트레이서 ensure_schema() 와 같은 DB 에 겹쳐 돌아도 안전)
--   · chat          = 리테일 실습산출물/1주차/app/services/chat-service/src/main/resources/db/migration/V1__init.sql
--                     수정: mode 값 customer·marketer → operator 하나(FMC 1주차 범위), IF NOT EXISTS 추가
-- 정본: 데이터 계약 v0.2 = 산출물/최종/FMC/FMC_데이터계약.md + 산출물/services/fmc-simulator/contract/schema.yaml
--       저장소 구성 = 산출물/sdd/01_planning/03_architecture/fmc_architecture.md FC-12
-- 하지 않은 것(정본 제안으로 분리 — 설계서 §6): bronze.event(G-2), 등급 칼럼(G-4), 값 이상 알람 칼럼(G-6)
-- 비밀 값 없음. 읽기 전용 역할은 grant_ro.sql 이 만든다.
-- 실행: psql -v ON_ERROR_STOP=1 -f V1__init.sql  (Flyway 를 쓰면 fmc-data 기동 시 같은 파일을 적용)
-- =====================================================================

-- ---------- bronze · ops : fmc-tracer db.py DDL (그대로) ----------
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS bronze.trace (
    collect_id    text        NOT NULL,
    equipment_id  text        NOT NULL,
    svid          integer     NOT NULL,
    value         double precision,
    event_ts      timestamptz NOT NULL,
    received_ts   timestamptz NOT NULL,
    ingested_ts   timestamptz NOT NULL,
    run_id        text        NOT NULL,
    record        jsonb       NOT NULL,
    PRIMARY KEY (run_id, collect_id)
);
CREATE INDEX IF NOT EXISTS trace_eq_recv ON bronze.trace (equipment_id, received_ts);

CREATE TABLE IF NOT EXISTS bronze.heartbeat (
    collect_id          text        NOT NULL,
    equipment_id        text        NOT NULL,
    hop_id              text        NOT NULL,
    hb_kind             text        NOT NULL,
    expected_interval_s double precision NOT NULL,
    received_ts         timestamptz NOT NULL,
    ingested_ts         timestamptz NOT NULL,
    run_id              text        NOT NULL,
    record              jsonb       NOT NULL,
    PRIMARY KEY (run_id, collect_id)
);
CREATE INDEX IF NOT EXISTS hb_eq_hop_recv ON bronze.heartbeat (equipment_id, hop_id, received_ts);

CREATE TABLE IF NOT EXISTS ops.alert (
    alert_id     bigserial PRIMARY KEY,
    run_id       text        NOT NULL,
    at_ts        timestamptz NOT NULL,
    equipment_id text        NOT NULL,
    hop_id       text,
    from_state   text        NOT NULL,
    to_state     text        NOT NULL,
    message      text        NOT NULL
);

-- ---------- silver · gold : 자리만 (G-1) ----------
-- NL2SQL 허용 스키마 4개(bronze·silver·gold·ops, FMC-F004-AC2)를 grant_ro.sql 이 한 번에 다루도록 스키마만 둔다.
-- 테이블 정의는 정본(FC-12·데이터 계약)에 칼럼 표가 올라온 뒤 V2 이후로 추가한다.
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- ---------- chat : 리테일 chat-service V1 복사 후 수정 ----------
-- 개인정보: 메시지 본문은 애플리케이션이 마스킹한 뒤 저장한다(리테일 NFR-05 와 같은 방식). 회원 테이블 없음.
-- NL2SQL 읽기 전용 역할(fmc_ro)은 이 스키마를 읽지 못한다(허용 스키마 밖 — grant_ro.sql).
CREATE SCHEMA IF NOT EXISTS chat;

CREATE TABLE IF NOT EXISTS chat.conversation (
    conversation_id  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    mode             VARCHAR(16)  NOT NULL DEFAULT 'operator' CHECK (mode IN ('operator')),  -- FMC 1주차: 운영자 모드 하나
    title            VARCHAR(200),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_conversation_updated ON chat.conversation (updated_at DESC);

CREATE TABLE IF NOT EXISTS chat.message (
    message_id       UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id  UUID         NOT NULL REFERENCES chat.conversation (conversation_id) ON DELETE CASCADE,
    role             VARCHAR(16)  NOT NULL CHECK (role IN ('user', 'assistant')),
    content          TEXT         NOT NULL,
    citations        JSONB        NOT NULL DEFAULT '[]'::jsonb,  -- SSE citation 이벤트 목록(공개 문서 청크 인용, FMC-F005-AC1)
    route            TEXT[]       NOT NULL DEFAULT '{}',          -- 지나간 노드 [router, diag|nl2sql|faq, critic]
    needs_review     BOOLEAN      NOT NULL DEFAULT FALSE,
    request_id       VARCHAR(64),                                 -- X-Request-Id
    ttft_ms          INTEGER      CHECK (ttft_ms IS NULL OR ttft_ms >= 0),
    total_ms         INTEGER      CHECK (total_ms IS NULL OR total_ms >= 0),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_message_conversation_time ON chat.message (conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_message_request_id        ON chat.message (request_id);

CREATE TABLE IF NOT EXISTS chat.feedback (
    message_id  UUID         PRIMARY KEY REFERENCES chat.message (message_id) ON DELETE CASCADE,
    rating      VARCHAR(8)   NOT NULL CHECK (rating IN ('up', 'down')),
    reason      VARCHAR(500),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_feedback_rating_time ON chat.feedback (rating, updated_at DESC);
