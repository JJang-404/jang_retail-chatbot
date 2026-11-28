-- =====================================================================
-- FMC V2__indexes.sql  (W1-P3-06-J · SQL 예시 성능 — 실시간 데이터가 쌓여도 5초 안)
-- 왜: run_id='live' 가 60분 보존으로 약 17만 행·190 MB 까지 늘었고, 기존 인덱스는 PK(run_id, collect_id)와
--     (equipment_id, received_ts) 둘뿐이라 SQL 예시·fmc-data 조회가 거의 다 전체 훑기(Seq Scan)였다.
--     측정·판단 근거: P4_개발/W1-P3-06_J_SQL성능_검증.md, 설명: P3_설계/W1-P3-06_SQL예시.md §6
--
-- 실행: V1__init.sql 다음, 스키마 소유자(postgres)로. apply-schemas.sh 가 V1 → V2 → grant_ro 순서로 적용한다.
--   psql -X -v ON_ERROR_STOP=1 -f V2__indexes.sql      (-1/--single-transaction 금지 — 아래 CONCURRENTLY 때문)
-- 멱등: 모두 CREATE INDEX CONCURRENTLY IF NOT EXISTS — 다시 실행하면 이미 있는 것은 건너뛴다.
-- CONCURRENTLY(공식 문서 sql-createindex "Building Indexes Concurrently"):
--   · 쓰기(fmc-live 적재·보존 삭제)를 막지 않고 만든다 — 실시간 적재 중 적용해도 된다. 대신 테이블을 두 번 훑어 더 오래 걸린다.
--   · 트랜잭션 블록 안에서 실행할 수 없다(psql -1 금지).
--   · 중간에 실패하면 INVALID 인덱스가 같은 이름으로 남고, IF NOT EXISTS 는 그것을 '있음'으로 보고 건너뛴다.
--     → 맨 아래 점검이 INVALID 를 찾으면 오류로 멈춘다. 그때: DROP INDEX CONCURRENTLY <이름>; 후 이 파일을 다시 실행.
-- 비밀 값 없음.
-- =====================================================================

-- ---------- bronze.trace ----------
-- ① 장비·센서(SVID) 시계열: 중복 수집(SQL-07)·순서 역전(SQL-08)·fmc-data 웨이퍼 조회(svid = …)
CREATE INDEX CONCURRENTLY IF NOT EXISTS trace_run_eq_svid_evt
    ON bronze.trace (run_id, equipment_id, svid, event_ts);

-- ② 센서 이름 + Step (+ 수신 시각) — FDC Item 예시 대부분이 거는 조건(SQL-12~22·27·29)
--    record->>'…' 식 그대로 인덱스(식 인덱스). 쿼리의 식이 글자 그대로 같아야 탄다: record->>'sensor_name'
--    received_ts 를 끝에 둬서 '최근 30분' 창까지 인덱스 안에서 거른다.
CREATE INDEX CONCURRENTLY IF NOT EXISTS trace_run_sensor_step_recv
    ON bronze.trace (run_id, (record->>'sensor_name'), (record->>'step_id'), received_ts);

-- ③ 웨이퍼 ID — 특정 웨이퍼 추적, fmc-data wafer_points·step_bounds(wafer_id = ANY(…))
CREATE INDEX CONCURRENTLY IF NOT EXISTS trace_run_wafer
    ON bronze.trace (run_id, (record->>'wafer_id'));

-- ④ 수신 시각 창 — '최근 N분' 예시(SQL-01·03·04·06·09·10·11·28), fmc-live 보존 삭제(received_ts < now()-60분),
--    fmc-data latest_trace(run_id + received_ts 범위)
CREATE INDEX CONCURRENTLY IF NOT EXISTS trace_run_recv
    ON bronze.trace (run_id, received_ts);

-- ⑤ 적재 시각 — fmc-data run_anchor·max_ingested(min/max(ingested_ts) WHERE run_id)·path_input(ingested_ts 범위)
--    없으면 화면 폴링마다 실행 전체를 훑는다(측정 때 이 조회가 수십 개 겹쳐 PostgreSQL 이 메모리 초과로 재시작됨).
CREATE INDEX CONCURRENTLY IF NOT EXISTS trace_run_ingest
    ON bronze.trace (run_id, ingested_ts);

-- ---------- bronze.heartbeat ----------
-- ⑥ 장비·구간별 생존 신호(SQL-02·04·05)
CREATE INDEX CONCURRENTLY IF NOT EXISTS hb_run_eq_hop_recv
    ON bronze.heartbeat (run_id, equipment_id, hop_id, received_ts);
-- ⑦ fmc-data run_anchor·max_ingested·path_input
CREATE INDEX CONCURRENTLY IF NOT EXISTS hb_run_ingest
    ON bronze.heartbeat (run_id, ingested_ts);

-- ---------- ops.alert ----------
-- ⑧ 실행별 알람 시각(SQL-23~26, fmc-data count_alerts·alerts)
CREATE INDEX CONCURRENTLY IF NOT EXISTS alert_run_at
    ON ops.alert (run_id, at_ts);

-- ---------- 통계 갱신 ----------
-- 식 인덱스는 ANALYZE 해야 식 값의 분포 통계가 생겨 플래너가 선택도를 제대로 본다(공식 문서 sql-analyze·indexes-expressional).
ANALYZE bronze.trace;
ANALYZE bronze.heartbeat;
ANALYZE ops.alert;

-- ---------- 점검: INVALID 인덱스(CONCURRENTLY 실패 흔적)가 있으면 멈춘다 ----------
DO $$
DECLARE bad text;
BEGIN
    SELECT string_agg(c.relname, ', ') INTO bad
    FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
    WHERE NOT i.indisvalid
      AND c.relname IN ('trace_run_eq_svid_evt', 'trace_run_sensor_step_recv', 'trace_run_wafer', 'trace_run_recv',
                        'trace_run_ingest', 'hb_run_eq_hop_recv', 'hb_run_ingest', 'alert_run_at');
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'V2: INVALID 인덱스 %, DROP INDEX CONCURRENTLY 후 다시 실행', bad;
    END IF;
END
$$;
