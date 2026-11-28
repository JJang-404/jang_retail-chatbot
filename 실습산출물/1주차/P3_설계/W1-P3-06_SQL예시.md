# W1-P3-06 SQL 예시 — 회색 예시(예상 입력)와 실무 FDC SQL

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P3-06-C (모니터링 재설계 §7 담당 C) |
| 주차·단계 | 1주차 · P3 설계 |
| 작성일 | 2026-11-27 |
| 입력(근거) | [W1-P3-06 모니터링재설계](W1-P3-06_모니터링재설계.md) §3-1 `GET /fmc/sql/examples`·§5, 정본 FMC-F010-AC1·AC2(`산출물/sdd/01_planning/01_feature/fmc_feature_spec.md`), 스키마 [V1__init.sql](../app/platform/data/postgres/V1__init.sql)·[V2__indexes.sql](../app/platform/data/postgres/V2__indexes.sql)·[schema_catalog.json](../app/platform/data/postgres/schema_catalog.json), SQL 검사기 [checker.py](../app/services/fmc-agent/app/agents/nl2sql/checker.py), 평가셋 [nl2sql_q30.json](../app/tests/eval/nl2sql_q30.json), 사용자 SQL 강의 자료(`SQL/자료` 1~7주차), 업무 내용(Data Collection·Data Validation·FDC Item·Sampling Rate·Context·Limit·Alarm Tuning·FP%) |
| 상태 | 검증 — [W1-P3-06_C_SQL예시_검증](../P4_개발/W1-P3-06_C_SQL예시_검증.md) (29개 SQL 전부 `fmc_ro` 실행·검사기 통과), 성능 [W1-P3-06_J_SQL성능_검증](../P4_개발/W1-P3-06_J_SQL성능_검증.md) (실시간 18.6만 행에서 29개 모두 게이트웨이 경유 최대 721 ms·실패 0) |

## 0. 과제 요구 → 위치

| 요구 | 정본·근거 | 위치 |
|---|---|---|
| 회색 예시(자연어·실무 SQL), SQL ≥ 30% | FMC-F010-AC2, 재설계 §5 | [`sql_examples.json`](../app/data/seed/sql_examples.json), 이 문서 §1 |
| 모든 SQL 은 `fmc_ro` 로 SELECT 1문장·≤1,000행·5초 | FMC-F010-AC1, ADR-204, [checker.py](../app/services/fmc-agent/app/agents/nl2sql/checker.py) | [검증](../P4_개발/W1-P3-06_C_SQL예시_검증.md) §2 |
| 각 예시에 `purpose`·`practice_note` | 재설계 §3-1·§5 | §1 필드 표 |
| 화면 "실무에서 쓰는 SQL" 목록(목적·설명) | 재설계 §4 SCR-05 ④ | §2 범주 표 |
| 실시간 데이터가 쌓여도 5초 안(빠르고 안 깨지게) | FMC-F004-AC3·F010-AC1(5초), 측정 [J 검증](../P4_개발/W1-P3-06_J_SQL성능_검증.md) | §6 성능·인덱스 |

## 1. 원천 파일과 형식

- 원천: [`app/data/seed/sql_examples.json`](../app/data/seed/sql_examples.json) — **배열 45건**(SQL 29 · 질문 16, SQL 비율 64% ≥ 30% — FMC-F010-AC2).
- fmc-data 가 `GET /api/fmc/sql/examples` 로 그대로 돌려준다(§3-1 응답이 배열이라 파일도 배열).
- 질문 창은 `kind=question`·`sql` 을 섞어 쓰고, SQL 창은 `kind=sql` 만 쓴다(§5).

| 필드 | 뜻 | 비고 |
|---|---|---|
| `id` | `SQL-01`~`SQL-29`, `Q-01`~`Q-16` | |
| `kind` | `sql` \| `question` | 계약 필드 |
| `title` | 목록·툴팁에 쓸 한 줄 | 계약 필드 |
| `text` | 회색으로 보일 입력값(SQL 은 여러 줄) | 계약 필드. Tab 이면 이 값을 그대로 채운다 |
| `purpose` | 무엇을 확인하나 | 계약 필드 |
| `practice_note` | 실무에서 언제 쓰나 + MS SQL·Oracle 문법 차이 | 계약 필드 |
| `category` | 아래 §2 범주(화면 "실무에서 쓰는 SQL" 목록의 묶음) | 추가 필드 |
| `answerable`·`related_sql`·`not_answerable_reason` | 질문만: 지금 데이터로 답할 수 있나, 답에 쓰는 SQL, 못 하면 이유 | 추가 필드 |

SQL 작성 규칙(모두 검증함): PostgreSQL 18 · SELECT 1문장 · 스키마 `bronze`·`silver`·`gold`·`ops` 만 · **LIMIT 을 직접 적음(≤ 1,000)** · 검사기 금지 함수(pg_*·current_setting 등)와 FROM 절 테이블 함수 없음.

## 2. 실무 SQL 범주

| 범주 | 예시 ID | 언제 쓰나 | 무엇을 확인 | MS SQL·Oracle 차이(요지) |
|---|---|---|---|---|
| 데이터 신선도·수집 지연 | SQL-01~05 | 아침 점검, 알람 직후, 수집기 재시작 뒤 | 실행·기간, 구간별 마지막 생존 신호 나이(지연 2×·끊김 5×), 수신−발생 시각 차(p95·음수=시계 어긋남), 값만 멈춘 장비, 신호 공백 | 시간 차: MS SQL `DATEDIFF(_BIG)`, Oracle 은 INTERVAL→초 변환. `percentile_cont` 는 MS SQL 에서 집계가 아니라 분석 함수(OVER 필요). `NULLS FIRST` 는 MS SQL 없음 |
| 결측·중복·순서 확인(Data Validation) | SQL-06~10 | 전처리·모델 학습 전, 파일 재처리 뒤 | 센서별 결측률, 중복 수집, 순서 역전, 웨이퍼별 센서·샘플 완전성, Context(Lot·Wafer·Recipe·Step) 빈 행 | `FILTER (WHERE …)` 는 PostgreSQL 전용 → `SUM(CASE WHEN … THEN 1 ELSE 0 END)`. JSON 키는 둘 다 `JSON_VALUE(record,'$.키')`(실무 DB 는 보통 정규 칼럼) |
| 샘플링 주기 확인 | SQL-11~12 | Sampling Rate 설정·변경 뒤, 리샘플 기준 정할 때 | 연속 샘플 간격·Hz, Step 별 샘플 수·길이 | `LAG` 는 같음, 간격 계산만 시간 함수 차이 |
| 웨이퍼·Step 요약 통계(FDC Item) | SQL-13~16 | FDC 모델·Limit 입력 만들 때 | 평균·최대·최소·σ, Step 안 기울기(`regr_slope`)·R², 세로→가로 피벗, 세정 후 매수와 상관 | σ: MS SQL `STDEV`, Oracle `STDDEV_SAMP`. **`regr_slope`·`corr` 는 Oracle 있음 / MS SQL 없음**(합계식으로 직접 계산). 피벗은 `CASE` 또는 `PIVOT` |
| Lot별·장비별 비교(TTTM) | SQL-17~19 | 장비 간 매칭, Lot 단위 이슈 | 장비 평균·σ·전체 대비 σ 배수, Lot 평균·범위, 센서별 장비 순위 | 창 함수(`avg() OVER ()`, `DENSE_RANK`) 같음 |
| 기준선 대비 이탈(±3σ, UCL/LCL) | SQL-20~21 | Limit 설정, 이탈 원인 센서 고를 때 | 처음 10매 기준선 UCL/LCL 과 판정(OUT), 장비×센서 z 상위 20 | CTE·`ROW_NUMBER` 같음. 상위 N 은 `TOP 20` / `FETCH FIRST 20 ROWS ONLY` |
| 연속 이탈 N매 | SQL-22 | 드리프트 조기 감지(런 규칙) | 평균 한쪽으로 연속 N매 구간(섬과 틈) | 같음 |
| 알람 집계·FP 확인 | SQL-23, 25, 26 | Alarm Tuning, 주간 알람 리뷰 | 장비·구간별 지연·끊김·복귀 건수, 30초 안 저절로 풀린 알람 비율(FP 후보), 5분 단위 몰림 | `LEAD` 같음. 5분 묶기: `date_bin` ↔ MS SQL 2022 `DATE_BUCKET` ↔ Oracle `TRUNC`+분 계산 |
| 구간별 끊김 시간 합계 | SQL-24 | 월간 수집 가동률 보고 | 알람 시작~복귀를 한 건으로 묶어 구간별 합계·최장 | 상관 서브쿼리 같음(MS SQL 은 `OUTER APPLY` 도 씀) |
| 윈도 함수 | SQL-27~28 | 추세 그래프, 영향 Lot·Wafer 찾기 | 5매 이동평균·직전 대비 변화, 장비별 최신 Context(`row_number`=1) | `ROWS BETWEEN 4 PRECEDING` 같음. PostgreSQL `DISTINCT ON` 은 둘 다 없음 → `ROW_NUMBER` |
| CTE·서브쿼리 | SQL-29 (CTE 는 대부분 예시에 씀) | 단계를 나눠 계산할 때 | 장비 평균보다 높은 웨이퍼 | 같음(Oracle 은 `WITH` 앞에 다른 구문 금지) |

공통 차이: 행 제한 `LIMIT n` ↔ MS SQL `SELECT TOP n`(또는 `OFFSET … FETCH`) ↔ Oracle `FETCH FIRST n ROWS ONLY`(12c+, 이전은 `ROWNUM`). 형 변환 `::numeric` ↔ `CAST(… AS DECIMAL/NUMBER)`. `GROUP BY` 는 별칭이 아니라 식을 반복(MS SQL·Oracle).
MS SQL·Oracle 문법은 실행 확인하지 않았다(사내 DB 없음) — 버전 의존 항목(`DATE_BUCKET` 2022+, `FETCH FIRST` 12c+)은 회사 DB 버전으로 다시 확인한다.

## 3. run_id 규칙 (live·재생 샘플 둘 다)

- SQL 은 `run_id = 'live'` 를 **상수로 직접 적는다**(`max(run_id)` 하위 쿼리 안 씀). 상수여야 플래너가 인덱스 첫 칼럼(run_id)으로 바로 좁히고, `live` 보다 뒤 글자 실행(예: `w1p404-…`)이 잘못 잡히는 일도 없다.
- 재생 샘플만 보려면 `run_id = 'e2e-sample'` 로 바꾼다. 재생 샘플은 2026-01-05 데이터라 `now()` 기준 시간 창(아래)에 안 들어온다 — 그때는 시간 창 줄을 지운다. SQL-02 는 `now()` 기준 나이(`age_now_s`)와 같은 실행 안 최신 대비(`behind_latest_s`)를 같이 둔다.
- 원시 샘플을 훑는 Data Validation 예시 12개(SQL-03·06~11·15·16·19·21·28)는 **최근 30분 창** `AND received_ts > now() - interval '30 minutes'` 를 건다(샘플끼리 비교하는 SQL-08 순서 역전·SQL-11 샘플링 주기는 10분 — §6-2). 웨이퍼 요약·기준선·추세(SQL-12~14·17·18·20·22·27·29)는 창을 걸지 않는다 — 이유는 각 `practice_note`.
- 실시간(`live`)은 fmc-live 가 60분 보존(오래된 행 삭제)이라 창이 없어도 최대 약 19만 행이다. 운영 DB(보존 수개월)에서는 모든 예시에 기간 조건을 붙인다.

## 4. 질문 예시 — 지금 답할 수 있나

| ID | 질문 | 답 가능 | 답에 쓰는 SQL / 못 하는 이유 |
|---|---|---|---|
| Q-01 | 지금 수신이 늦거나 끊긴 장비 있어요? | 예 | SQL-02 |
| Q-02 | 센서 값 발생 시각과 수집 시각 차이가 가장 큰 장비는? | 예 | SQL-03 |
| Q-03 | 값이 비어 있는(결측) 센서가 있어요? | 예 | SQL-06 |
| Q-04 | 같은 값이 두 번 들어온 중복 수집이 있어요? | 예 | SQL-07(0행 = 없음) |
| Q-05 | 센서별 실제 샘플링 주기가 몇 Hz예요? | 예 | SQL-11 |
| Q-06 | 최근 웨이퍼들의 DEP 단계 HTR_PV 평균·최대·최소 | 예 | SQL-13 |
| Q-07 | DEP 단계에서 HTR_PV 가 계속 오르는 웨이퍼가 있어요? | 예 | SQL-14 |
| Q-08 | DEP 단계 CHAMBER_PRESSURE 를 장비끼리 비교해 줘 | 예 | SQL-17·19 |
| Q-09 | Lot별 HTR_PV 평균과 산포를 비교해 줘 | 예 | SQL-18 |
| Q-10 | 기준선 ±3σ 를 벗어난 웨이퍼가 있어요? | 예 | SQL-20 |
| Q-11 | 평균보다 한쪽으로 연속해서 치우친 웨이퍼가 몇 매예요? | 예 | SQL-22 |
| Q-12 | 구간별로 끊기거나 늦었던 시간이 모두 몇 초예요? | 예 | SQL-24 |
| Q-13 | 장비마다 지금 처리 중인 Lot·Wafer·Recipe·Step 은? | 예 | SQL-28 |
| Q-14 | 오늘 오알람(FP) 비율이 몇 %예요? | **아직 아님** | 사람 판정 라벨(실제 이상/오알람) 칼럼 없음 → SQL-25 '저절로 풀린 알람 비율'로 근사만. 화면 KPI `fp_rate` 는 fmc-data 판정 루프 |
| Q-15 | 어제 DEP 단계 HTR_PV 알람이 몇 건이에요? | **아직 아님** | ops.alert 는 경로 알람만, 센서·Step 칼럼 없음(갭 G-6) → SQL-20·23 으로 대신 |
| Q-16 | LOT-07-0001 시작·끝과 그 전 세정 시각은? | **아직 아님** | bronze.event 없음(갭 G-2) → 첫·마지막 웨이퍼 시각(SQL-18)·`wafers_since_clean`(SQL-28)으로 근사 |

"답 가능"은 데이터·SQL 로 답이 나온다는 뜻이다(관련 SQL 실행 확인). NL2SQL 모델이 그 SQL 을 맞게 만드는지는 별도(W1-P4-04 EX 0.80).

## 5. 사용자 SQL 학습 내용과 연결

강의 자료(1~7주차)에서 다룬 개념을 예시에 어디서 쓰는지만 적는다(본문 인용 없음).

| 학습 개념 | 예시 |
|---|---|
| SELECT·WHERE·GROUP BY·HAVING(3주차) | SQL-07(중복 = HAVING count>1), SQL-16·22 |
| 서브쿼리(4주차) | SQL-24(상관 서브쿼리), SQL-29(파생 테이블) |
| JOIN·UNION(4주차) | SQL-04(FULL OUTER JOIN), SQL-20·29 |
| 탐색적 분석·기초통계량(5주차) | SQL-13(평균·최대·최소·σ), SQL-03(p95), SQL-16(상관) |
| 전처리: 코드→레이블·결손 대치·세로↔가로 변환·플래그·일시 테이블(5주차) | SQL-02·09·20(CASE 레이블), SQL-04(COALESCE), SQL-15(피벗), SQL-06·10(조건 건수), CTE 전반(일시 테이블 대신) |
| 집계·분석 쿼리: 순위·LAG/LEAD·구간 나누기·CTE 묶음(6~7주차) | SQL-19(DENSE_RANK), SQL-05·08·25·27(LAG/LEAD), SQL-26(시간 구간), SQL-20·22(여러 단계 CTE) |

## 6. 성능·인덱스

측정 숫자·명령은 [W1-P3-06_J_SQL성능_검증](../P4_개발/W1-P3-06_J_SQL성능_검증.md). 여기는 왜·어떻게만 적는다.

### 6-1. 왜 느렸나

- `bronze.trace` 의 `live` 실행이 60분 보존으로 약 17~19만 행, 테이블 170 MB 를 넘었다. 행마다 원 레코드(`record` jsonb, 약 1 KB)를 통째로 들고 있다.
- 인덱스는 PK(run_id, collect_id)와 (equipment_id, received_ts) 둘뿐 → `run_id = 'live' AND record->>'sensor_name' = 'HTR_PV'` 같은 조건이 모두 **Seq Scan**(테이블 전체 2만여 페이지를 읽고 행마다 jsonb 를 풀어 비교).
- 같은 DB(파드 CPU 1코어)를 fmc-data 화면 폴링도 쓴다. 그 조회(`min(ingested_ts) WHERE run_id = …` 등)도 인덱스가 없어 매번 실행 전체를 훑었고, 수십 개가 겹치자 PostgreSQL 이 메모리 초과(OOMKilled)로 재시작했다. 그 상태에서 예시 29개 × 3회 중 65회가 실패(5초 초과·게이트웨이 8초 초과·DB 재시작 503).

### 6-2. 고친 것

**① 인덱스 8개** — [V2__indexes.sql](../app/platform/data/postgres/V2__indexes.sql) (`CREATE INDEX CONCURRENTLY IF NOT EXISTS` + `ANALYZE`, `apply-schemas.sh` 가 V1 다음에 적용). 적용 직후 인덱스 크기 +28 MiB(trace 26→53 MiB, heartbeat 2.2→3.2 MiB) — 테이블 본체(약 190 MB)의 15% 정도.

| 인덱스 | 칼럼 | 쓰는 곳 |
|---|---|---|
| `trace_run_sensor_step_recv` | run_id, `(record->>'sensor_name')`, `(record->>'step_id')`, received_ts | FDC Item·TTTM·기준선 예시(SQL-12~14·17·18·20~22·27·29) — 센서 하나만 읽는다(장비당 11개 중 1개) |
| `trace_run_recv` | run_id, received_ts | 최근 30분 창 예시, fmc-live 보존 삭제, fmc-data 최신 Context |
| `trace_run_eq_svid_evt` | run_id, equipment_id, svid, event_ts | 장비·센서 시계열, fmc-data 웨이퍼 조회 |
| `trace_run_wafer` | run_id, `(record->>'wafer_id')` | 특정 웨이퍼 추적, fmc-data `wafer_id = ANY(…)` |
| `trace_run_ingest` | run_id, ingested_ts | fmc-data 실행 시작·끝 시각(min/max) — 화면 폴링 부하의 주원인 |
| `hb_run_eq_hop_recv` · `hb_run_ingest` | heartbeat 같은 방식 | SQL-02·04·05, fmc-data 경로 판정 |
| `alert_run_at` | run_id, at_ts | SQL-23~26, 알람 목록 |

- **식 인덱스는 쿼리의 식이 글자 그대로 같아야 탄다**: `record->>'sensor_name'` 은 타고, `record->'sensor_name'`(→ 하나, jsonb 반환)·`(record->>'sensor_name')::text` 는 다른 식이라 안 탄다.
- 인덱스마다 쓰기 비용이 든다(행 추가 때 8개를 함께 갱신). fmc-live 적재량(초당 약 50행)에서는 문제없지만, 쓰기가 많은 실무 테이블은 "자주 쓰는 조건"만 고른다.

**② 최근 30분 창** — 원시 샘플을 훑는 Data Validation 예시 12개에 `AND received_ts > now() - interval '30 minutes'`(샘플을 앞 샘플과 하나씩 비교하는 SQL-08·11 은 원시 행 전체 정렬이 필요해 10분). FDC 화면의 "최근 N분" 습관과 같다 — 데이터가 며칠 쌓여도 읽는 양이 창 크기에만 비례한다. MS SQL `received_ts > DATEADD(minute, -30, SYSUTCDATETIME())`, Oracle `received_ts > SYSTIMESTAMP - INTERVAL '30' MINUTE`. 웨이퍼 요약·기준선(처음 10매)·추세·Lot 비교는 창 경계에서 잘리면 값이 틀어져 창 대신 ①의 센서 인덱스로 빠르게 한다.

**③ 정렬에 큰 칼럼 안 싣기** — 창 함수(`lag`·`row_number`) 앞 정렬은 PARTITION BY·ORDER BY 에 없는 칼럼을 통째로 싣는다. SQL-11 은 `svid` 대신 `record->>'sensor_name'` 을 PARTITION BY 에 두어(1:1) jsonb 를 정렬에서 뺐고(디스크 임시 파일 85 MB → 0), SQL-28 은 작은 칼럼으로 1등만 고른 뒤 8행을 PK 로 다시 찾아 붙인다.

### 6-3. EXPLAIN 읽는 법 — SQL-13 전·후

`EXPLAIN (ANALYZE, BUFFERS)` 를 앞에 붙이면 실제로 실행하고 계획·시간을 보여 준다(관리 계정으로 실행 — SQL 창은 SELECT 만). 아래에서 위로 읽는다: 맨 아래가 데이터를 읽는 노드.

| 볼 것 | 뜻 |
|---|---|
| `Seq Scan` / `Index Scan using …` / `Bitmap Index Scan` | 테이블 전체 읽기 / 인덱스로 찾아 읽기 / 인덱스로 페이지 목록을 만든 뒤 읽기 |
| `Rows Removed by Filter` | 읽고 버린 행 — 크면 인덱스가 없거나 못 탄 것 |
| `Buffers: shared hit=… read=…` | 읽은 8 KB 페이지 수(hit=메모리, read=디스크·OS 캐시) — 작을수록 좋다 |
| `temp written=…` · `Sort Method: external merge` | 정렬·집계가 work_mem(4 MB)을 넘어 디스크 임시 파일을 씀 |
| `actual time=…` · `Execution Time` | 노드별·전체 실제 시간(ms) |

전(V1 인덱스만, 실시간 17만 행):

```text
Parallel Seq Scan on trace (actual time=9.289..316.573 rows=2907.33 loops=3)
  Filter: (((record ->> 'wafer_id') IS NOT NULL) AND (run_id = 'live') AND ((record ->> 'sensor_name') = 'HTR_PV'))
  Rows Removed by Filter: 58124
  Buffers: shared hit=15135 read=8620
Execution Time: 489.785 ms        ← DB 한가할 때. 화면 폴링이 겹치면 게이트웨이 8초 초과(504) 3/3
```

후(V2, 18.6만 행):

```text
Index Scan using trace_run_sensor_step_recv on trace (actual time=0.028..17.693 rows=9540.00 loops=1)
  Index Cond: ((run_id = 'live') AND ((record ->> 'sensor_name') = 'HTR_PV'))
  Filter: ((record ->> 'wafer_id') IS NOT NULL)
  Buffers: shared hit=5554 read=4048
Execution Time: 29.638 ms         ← 행이 더 많은데 1/16. 버린 행 없음, 읽은 페이지 2.4만 → 0.96만
```

### 6-4. Silver 요약 테이블 — 지금은 만들지 않는다(결정)

후보: `silver.wafer_step_summary`(장비·Lot·Wafer·Recipe·Step·센서별 n·평균·최소·최대·σ·기울기) 머티리얼라이즈드 뷰를 주기적으로 `REFRESH … CONCURRENTLY`.

| 판단 | 근거 |
|---|---|
| 지금 필요 없음 | V2 인덱스만으로 웨이퍼 요약 예시(SQL-13·14·17·18·20·22·27·29)가 서버 7~90 ms. 목표(≤ 1.5초)의 1/15 이하 |
| 정본에 칼럼 정의가 없음 | V1 이 silver·gold 를 "자리만" 둔 이유(갭 G-1, FC-12 칼럼 표 대기). 여기서 먼저 만들면 정본과 어긋난다(J-1) |
| 갱신 주인이 없음 | 머티리얼라이즈드 뷰는 누가 REFRESH 하지 않으면 멈춘 데이터를 보여 준다. 전체 재계산 1회 = 지금 테이블 전체 읽기(1코어 DB 에 수백 ms~수 초)라 1분마다 돌리면 이번에 없앤 부하가 돌아온다 |
| 실무 방식은 증분 | FDC 는 웨이퍼가 끝날 때 그 웨이퍼 요약값만 계산해 넣는다(Summary/FDC Item 테이블). 전체 REFRESH 보다 fmc-data 판정 루프가 웨이퍼 종료 때 INSERT 하는 쪽이 맞다 |

다시 볼 때: 보존이 며칠 이상으로 늘거나, 웨이퍼 요약 예시가 서버 500 ms 를 넘거나, 정본 FC-12 에 Silver 칼럼 표가 생기면 — 그때 V3 로 `silver.wafer_step_summary` 테이블 + fmc-data 증분 INSERT 를 설계한다. 원본에서 직접 계산하는 지금 예시는 "원본에서 직접 계산" 교육용으로 남긴다.

### 6-5. MS SQL·Oracle 에서는

| PostgreSQL | MS SQL | Oracle |
|---|---|---|
| 식 인덱스 `((record->>'sensor_name'))` | 계산 칼럼 `sensor_name AS JSON_VALUE(record,'$.sensor_name')` + 그 칼럼 인덱스 | 함수 기반 인덱스 `CREATE INDEX … ON t (JSON_VALUE(record,'$.sensor_name'))` |
| `CREATE INDEX CONCURRENTLY` | `CREATE INDEX … WITH (ONLINE = ON)`(Enterprise 등 판에 따라) | `CREATE INDEX … ONLINE` |
| `EXPLAIN (ANALYZE, BUFFERS)` | 실제 실행 계획(SSMS) · `SET STATISTICS IO, TIME ON` | `DBMS_XPLAN.DISPLAY_CURSOR(format => 'ALLSTATS LAST')` |

실무 DB 는 Context(Lot·Wafer·Step·센서 이름)를 jsonb 가 아니라 정규 칼럼으로 두는 경우가 많아 보통 인덱스로 충분하다. MS SQL·Oracle 문법은 실행 확인하지 않았다(사내 DB 없음).
