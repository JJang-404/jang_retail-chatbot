# W1-P3-06-J 검증 — SQL 예시 성능(실시간 데이터가 쌓여도 빠르고 안 깨지게)

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P3-06-J-검증 |
| 주차·단계 | 1주차 · P4 개발(설계 산출물 성능 검증) |
| 작성일 | 2026-11-27 (실행 22:37~22:58 KST) |
| 입력(근거) | [W1-P3-06_SQL예시](../P3_설계/W1-P3-06_SQL예시.md) §6, [sql_examples.json](../app/data/seed/sql_examples.json), [V2__indexes.sql](../app/platform/data/postgres/V2__indexes.sql), [apply-schemas.sh](../app/scripts/apply-schemas.sh), FMC-F010-AC1(5초·1,000행), 이전 검증 [W1-P3-06_C](W1-P3-06_C_SQL예시_검증.md) |
| 상태 | 검증 — 29/29 실패 0, 게이트웨이 경유 최대 721 ms(목표 ≤ 1,500 ms) |

## 0. 과제 요구 → 위치

| 요구 | 위치 |
|---|---|
| 인덱스(멱등, CONCURRENTLY 주의) + ANALYZE, 클러스터 DB 적용·크기 | [V2__indexes.sql](../app/platform/data/postgres/V2__indexes.sql), §2·§3 |
| Silver(요약) 층 검토·결정 | [SQL예시 §6-4](../P3_설계/W1-P3-06_SQL예시.md) — 만들지 않음(근거 표) |
| 무거운 예시에 시간 창 + `practice_note`(MS SQL·Oracle 대응), `run_id = 'live'` 상수 | [sql_examples.json](../app/data/seed/sql_examples.json), [SQL예시 §3·§6-2](../P3_설계/W1-P3-06_SQL예시.md) |
| 29개 × 3회 게이트웨이 실행, 전·후 표, p95 ≤ 1,500 ms, 실패 0, 검사기 통과 | §2·§4 |
| EXPLAIN ANALYZE 전·후(가장 느린 것) | [SQL예시 §6-3](../P3_설계/W1-P3-06_SQL예시.md)(SQL-13) |
| 256 MB 넘는 작업 메모리가 필요한 쿼리 | §5 — 없음 |

## 1. 환경·실행 명령

- 실연동 스택(`app/scripts/dev-up.sh`): api-gateway :18080 → fmc-data `POST /api/fmc/sql`(검사기 → `fmc_ro`, 5초 제한, 게이트웨이 8초). PostgreSQL 18.7 `fmc-store/postgresql-0`(CPU 1코어, 메모리 512Mi → 측정 중 메인 세션이 1Gi 로 올림). fmc-live 가 `run_id='live'` 로 장비 8대 연속 적재, 60분 보존.
- 데이터: `bronze.trace` live 16.9만 행(전) → 18.8만 행(후, 보존 상한 근처). 테이블+인덱스 196 MB(전) → 262 MB(후, 인덱스 58 MB 포함).
- 측정 스크립트는 작업용 임시 폴더(산출물 아님). 서비스는 멈추지 않았다.
- 비밀(R-3): 인덱스 적용은 파드 안 로컬 소켓(`kubectl exec … psql -U postgres`, apply-schemas.sh 와 같은 방식)이라 비밀번호를 쓰지 않았다. apply-schemas 재실행 확인 때 `FMC_RO_PASSWORD` 는 Secret → 파이프(stdin) → 파드 환경 변수로만 넘겼다(스크립트와 같음). 출력·파일·인자에 값 없음.

```bash
# (1) 전 측정: 29개 SQL × 3회, POST http://127.0.0.1:18080/api/fmc/sql  → 상태·벽시계 ms·elapsed_ms·row_count
python3 bench.py sql_examples.before.json before.json 3
# (2) 적용(실시간 적재 중) + 다시 실행(멱등)
kubectl cp app/platform/data/postgres/V2__indexes.sql fmc-store/postgresql-0:/tmp/fmc-sql/V2__indexes.sql
kubectl exec -n fmc-store postgresql-0 -- psql -X -v ON_ERROR_STOP=1 -U postgres -d fmc -f /tmp/fmc-sql/V2__indexes.sql   # 2회
# (3) 빈 DB 에 V1 → V2 (새 설치 경로) — 임시 DB fmc_v2test 만들고 확인 뒤 DROP
# (4) apply-schemas.sh 의 PostgreSQL 단계(V1 → V2 → grant_ro) 그대로 재실행
# (5) 인덱스만 적용한 상태 측정(idx_only) → 예시 재작성 → 후 측정 2회(round4·5, 각 3회 = 예시당 6회)
python3 bench.py app/data/seed/sql_examples.json after_round4.json 3   # round5 같음
# (6) 실행계획·메모리: 예시마다 EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) — postgres
# (7) 검사기: fmc-agent checker.validate_sql() 29개 (fmc-data 검사기는 (1)(5) 엔드포인트가 매번 실행)
```

## 2. 결과

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| V2 적용 | 오류 0, 인덱스 8개 `indisvalid` | PASS — 8/8 valid, 34초(CONCURRENTLY, 적재 안 멈춤) | §3 |
| V2 멱등 | 다시 실행해도 오류 0 | PASS — 2·3회째 `already exists, skipping` 만 | 적용 로그 |
| 새 설치 경로 | 빈 DB 에 V1 → V2 | PASS — bronze·ops 인덱스 13개 생성, 임시 DB 삭제 | (3) |
| apply-schemas.sh | V1 → V2 → grant_ro 순서, `bash -n` | PASS — 오류 0, 그 뒤 `fmc_ro` 엔드포인트 정상 | (4) |
| 추가 크기 | 측정해 적음 | +28.3 MiB(약 29.7 MB) — trace 인덱스 25.8→53.1 MiB, heartbeat 2.2→3.2 MiB, alert +16 KiB | §3 |
| 실패 0 | 29개 × 6회 모두 HTTP 200 | PASS — 174/174 (전: 87회 중 65회 실패) | §4 |
| 속도 | 예시별 p95 ≤ 1,500 ms(게이트웨이 벽시계) | PASS — 최대 721 ms(SQL-10). 6회 표본이라 p95 = 최대값으로 봄 | §4 |
| 검사기 | fmc-data 검사기(엔드포인트) + fmc-agent 검사기 | PASS — 엔드포인트 174/174 통과, fmc-agent `validate_sql` 29/29 ok·LIMIT 자동 추가 없음 | (7) |
| `run_id` | `'live'` 상수, `max(run_id)` 없음 | PASS — 29개 텍스트에 `max(run_id)` 0건 | JSON 검사 |
| 작업 메모리 | 256 MB 넘는 노드 | 없음 — 메모리 최대 6.3 MB, 디스크 임시 최대 83 MB | §5 |

## 3. 인덱스 크기(적용 직후, live 약 17.5만 행)

| 인덱스 | 크기 |
|---|---|
| trace_run_sensor_step_recv | 9.3 MB |
| trace_run_eq_svid_evt | 7.6 MB |
| trace_run_recv | 5.7 MB |
| trace_run_ingest | 3.0 MB |
| trace_run_wafer | 1.4 MB |
| hb_run_eq_hop_recv · hb_run_ingest | 0.7 MB · 0.3 MB |
| alert_run_at | 16 kB |

## 4. 예시별 전·후

- **전**: V1 인덱스만, 원래 SQL(`run_id='live'`, 창 없음), 3회 최대. ✗ = 실패 수(SQL_TIMEOUT 5초, UPSTREAM_TIMEOUT 게이트웨이 8초). SQL-17 이후는 측정 도중 PostgreSQL 이 메모리 초과로 재시작해 503(측정 못 함).
- **인덱스만**: V2 적용, SQL 그대로, 3회 최대. **후**: V2 + 재작성 SQL, 6회(2라운드×3)의 중앙값·최대.
- 메인 세션 측정(같은 날 앞선 시각)도 SQL-08·11·16·18 이 2.5초 넘음·1건 5초 초과였다.
- 서버 ms·메모리 = postgres 로 `EXPLAIN ANALYZE` 1회(화면 폴링과 겹친 순간이면 커짐). 메모리 = 정렬·해시 노드 최대(kB), 임시 = 디스크 임시 파일(kB).

| ID | 전 ms | 인덱스만 ms | 후 중앙 ms | 후 최대 ms | 행 | 바꾼 SQL | 후 실행계획(읽기 노드) | EXPLAIN ms | 메모리 / 임시 kB |
|---|---|---|---|---|---|---|---|---|---|
| SQL-01 | 4,566 | 490 | 312 | 687 | 3 | — | Seq Scan | 94 | 25 / 6,720 |
| SQL-02 | 561 | 21 | 17 | 60 | 24 | — | Seq Scan | 4 | 48 / 0 |
| SQL-03 | 5,179 ✗1/3 SQL_TIMEOUT | 172 | 138 | 256 | 8 | 30분 창 | Bitmap Index trace_run_recv | 64 | 25 / 3,104 |
| SQL-04 | 5,000 | 102 | 114 | 329 | 8 | — | IndexOnly hb_run_eq_hop_recv, Seq Scan | 37 | 32 / 0 |
| SQL-05 | 194 | 172 | 27 | 89 | 8 | — | Seq Scan | 16 | 1,063 / 0 |
| SQL-06 | 4,709 | 467 | 102 | 186 | 88 | 30분 창 | Seq Scan | 75 | 32 / 0 |
| SQL-07 | 5,109 ✗2/3 SQL_TIMEOUT | 398 | 111 | 174 | 0 | 30분 창 | Bitmap Index trace_run_recv | 44 | 6,449 / 10,400 |
| SQL-08 | 5,113 ✗3/3 SQL_TIMEOUT | 1,227 | 84 | 124 | 0 | 10분 창 | Index trace_run_recv | 73 | 2,941 / 0 |
| SQL-09 | 5,090 ✗1/3 SQL_TIMEOUT | 287 | 124 | 126 | 200 | 30분 창 | Bitmap Index trace_run_recv | 113 | 68 / 5,288 |
| SQL-10 | 5,176 ✗2/3 SQL_TIMEOUT | 858 | 512 | 721 | 1 | 30분 창 | Seq Scan | 163 | 0 / 84,480 |
| SQL-11 | 5,619 ✗3/3 SQL_TIMEOUT | 312 | 198 | 212 | 88 | 10분 창 · 정렬에 jsonb 안 싣기 | Index trace_run_recv | 77 | 2,795 / 0 |
| SQL-12 | 5,105 ✗2/3 SQL_TIMEOUT | 40 | 94 | 108 | 200 | — | Index trace_run_sensor_step_recv | 23 | 1,305 / 0 |
| SQL-13 | 8,007 ✗3/3 UPSTREAM_TIMEOUT | 43 | 90 | 152 | 200 | — | Index trace_run_sensor_step_recv | 22 | 2,321 / 0 |
| SQL-14 | 8,012 ✗3/3 UPSTREAM_TIMEOUT | 22 | 62 | 112 | 200 | — | Index trace_run_sensor_step_recv | 8 | 657 / 0 |
| SQL-15 | 8,010 ✗3/3 UPSTREAM_TIMEOUT | 1,299 | 312 | 467 | 200 | 30분 창 | Seq Scan | 195 | 68 / 53,368 |
| SQL-16 | 8,013 ✗3/3 UPSTREAM_TIMEOUT | 1,339 | 221 | 280 | 88 | 30분 창 | Seq Scan | 998 | 2,321 / 53,504 |
| SQL-17 | — (503: DB 재시작) | 370 | 24 | 37 | 8 | — | Index trace_run_sensor_step_recv | 116 | 657 / 0 |
| SQL-18 | — (503: DB 재시작) | 100 | 18 | 18 | 100 | — | Index trace_run_sensor_step_recv | 10 | 657 / 0 |
| SQL-19 | — (503: DB 재시작) | 400 | 105 | 172 | 88 | 30분 창 | Seq Scan | 201 | 32 / 0 |
| SQL-20 | — (503: DB 재시작) | 36 | 24 | 29 | 500 | — | Index trace_run_sensor_step_recv | 85 | 657 / 0 |
| SQL-21 | — (503: DB 재시작) | 171 | 61 | 68 | 20 | 30분 창 | Bitmap Index trace_run_sensor_step_recv | 108 | 2,065 / 0 |
| SQL-22 | — (503: DB 재시작) | 27 | 19 | 20 | 200 | — | Index trace_run_sensor_step_recv | 86 | 657 / 0 |
| SQL-23 | — (503: DB 재시작) | 14 | 8 | 9 | 10 | — | Seq Scan | 0 | 32 / 0 |
| SQL-24 | — (503: DB 재시작) | 15 | 9 | 10 | 10 | — | Seq Scan | 0 | 25 / 0 |
| SQL-25 | — (503: DB 재시작) | 17 | 10 | 11 | 1 | — | Seq Scan | 0 | 26 / 0 |
| SQL-26 | — (503: DB 재시작) | 20 | 9 | 15 | 7 | — | Seq Scan | 0 | 26 / 0 |
| SQL-27 | — (503: DB 재시작) | 33 | 20 | 22 | 500 | — | Index trace_run_sensor_step_recv | 90 | 657 / 0 |
| SQL-28 | — (503: DB 재시작) | 939 | 128 | 200 | 8 | 30분 창 · 정렬에 jsonb 안 싣기 | Bitmap Index trace_run_recv, Index trace_pkey | 403 | 26 / 5,288 |
| SQL-29 | — (503: DB 재시작) | 48 | 26 | 28 | 500 | — | Index trace_run_sensor_step_recv | 90 | 657 / 0 |

요약: 전 실패 65/87 → 후 0/174. 후 최대 721 ms. 웨이퍼 요약·기준선 예시는 식 인덱스로 10~150 ms, Data Validation 은 시간 창으로 100~700 ms.

## 5. 작업 메모리(메인 세션 질문: 256 MB 넘게 필요한 쿼리)

- **없음.** `work_mem` 4 MB 라 노드마다 메모리는 그 안에서 끝나고 넘치는 부분은 디스크 임시 파일로 간다. 메모리 최대 6.3 MB(SQL-07 해시 집계), 임시 최대 83 MB(SQL-10 — `count(DISTINCT record->>'step_id')` 정렬이 jsonb 를 싣고 감), 53 MB(SQL-15·16 피벗·상관 — 같은 이유).
- OOM 은 쿼리 하나가 아니라 **겹침**이 원인: 인덱스 전에는 fmc-data 화면 폴링 조회(`SELECT least((SELECT min(ingested_ts) FROM bronze.heartbeat WHERE run_id=…), …)`, `SELECT DISTINCT ingested_ts FROM bronze.trace WHERE run_id=… AND equipment_id=…`, `SELECT DISTINCT ON (equipment_id) … record->>'lot_id'…`)가 실행 전체를 훑느라 수 초씩 걸려 **active 45개**까지 쌓였다(pg_stat_activity, 22:39). 백엔드마다 정렬·병렬 작업자·jsonb 해제 메모리가 더해져 512Mi 를 넘었다. V2 뒤에는 같은 시점 active 0~8개로 줄었다.

## 6. 실패·재시도 기록

| 회차 | 무엇 | 원인 | 조치 | 결과 |
|---|---|---|---|---|
| 1 | 전 측정 SQL-17~29 가 503 | 22:41 PostgreSQL OOMKilled(512Mi) → dev-up 의 PG port-forward(15432)도 끊김 | port-forward 만 다시 띄움(`kubectl port-forward … 15432:5432`, `$TMPDIR/fmc-dev/pids` 에 추가 — dev-down 이 정리). 서비스는 건드리지 않음 | 복구. 이후 메인 세션이 메모리 한도 1Gi 로 올리며 재시작 |
| 2 | 30분 창을 넣은 뒤 SQL-11 이 1.5~5.2초(400 1회) | 창 함수 정렬이 `record`(jsonb)를 통째로 싣고 디스크 임시 85 MB | PARTITION BY 에 `record->>'sensor_name'`(svid 와 1:1)을 둬 jsonb 를 정렬에서 뺌, SQL-28 은 키 먼저 고르고 나중에 붙이기 | 임시 0, 0.4~1.3초 |
| 3 | 라운드 2·3 에서 SQL-11 1,292 ms, SQL-08 1,519 ms | 원시 행 9만 개를 lag 로 정렬 + 화면 폴링과 겹침 | 샘플끼리 비교하는 두 예시만 창 10분(사유를 `practice_note` 에) | 라운드 4·5 최대 124 ms·212 ms |

## 7. 남은 일(이 작업 범위 밖 — 메인 세션)

- `00_산출물목록.md` 에 이 문서·V2 행 추가(수정 허용 파일 밖이라 안 함).
- `schema_catalog.json` 의 `tables[].indexes` 는 V1 인덱스만 적혀 있다. 고치면 fmc-agent 복사본(`app/services/fmc-agent/app/agents/nl2sql/schema_catalog.json`)과 같아야 한다는 테스트(`test_catalog_copy_in_sync`)가 깨지므로 두 파일을 같이 고칠 때 V2 인덱스를 넣는다. Silver 를 만들지 않아 새 객체는 없다.
- fmc-data 판정 루프·폴링 조회: 이제 V2 인덱스를 타지만, `run_anchor`(실행 시작 시각)는 바뀌지 않는 값이라 캐시하면 더 준다.
- 임시 파일이 큰 SQL-10·15·16(53~83 MB): 지금은 200~700 ms 라 두었다. 더 줄이려면 `work_mem` 을 세션에서만 올리거나 Silver 요약(§6-4 조건 충족 시).

