-- =====================================================================
-- chat-service V1__init.sql  (FMC W1-P4-02)
-- 출처(J-6): 플랫폼 DDL app/platform/data/postgres/V1__init.sql 의 "chat" 구간을 글자 그대로 복사.
--            (그 구간은 리테일 실습산출물/1주차/app/services/chat-service/.../V1__init.sql 을 복사해 mode 만 고친 것)
-- 소유: chat-service 단독. 스키마: chat
-- 모든 문장이 IF NOT EXISTS 라서 플랫폼 V1 이 먼저 적용된 DB 에서도 그대로 다시 돌려도 안전하다
-- (application.yaml spring.flyway.baseline-on-migrate=true, baseline-version=0 과 함께 쓴다).
-- 플랫폼 V1 의 chat 구간을 고치면 이 파일도 같이 고친다(SchemaValidationTest 가 두 파일 구간을 대조한다).
-- =====================================================================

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
