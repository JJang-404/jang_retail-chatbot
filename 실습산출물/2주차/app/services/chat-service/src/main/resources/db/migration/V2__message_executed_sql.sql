-- =====================================================================
-- chat-service V2  (FMC W1-P4-02)
-- 계약 chat.yaml Message.sql("F2 답변이면 실행한 SQL", FMC-F004-AC1)을 저장할 칼럼.
-- 플랫폼 V1(W1-P3-02)의 chat.message 에는 이 칼럼이 없다 → 데이터설계서·플랫폼 DDL 반영은 후속(검증 기록 '남은 일').
-- 칼럼 이름은 SQL 키워드와 겹치지 않게 executed_sql 로 두고, API 필드 이름은 계약대로 sql 이다.
-- =====================================================================

ALTER TABLE chat.message ADD COLUMN IF NOT EXISTS executed_sql TEXT;  -- done.sql (거절·F1·F3 이면 NULL)
