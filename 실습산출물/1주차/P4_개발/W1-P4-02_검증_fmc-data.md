# W1-P4-02 검증 — C) fmc-data

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-02_검증_fmc-data (메인 세션이 `W1-P4-02_검증.md`에 합친다) |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 (실행 RUN_TS 2611271744) |
| 입력(근거) | 프롬프트 [`FMC_1주차_실습_프롬프트.md`](../../../실습자료/FMC_1주차_실습_프롬프트.md) `### W1-P4-02` [요청] 3·4·5 · 계약 [`P3_설계/api/fmc-data.yaml`](../P3_설계/api/fmc-data.yaml) · DDL [`V1__init.sql`](../app/platform/data/postgres/V1__init.sql) · [데이터설계서](../P3_설계/W1-P3-02_데이터설계서.md) G-2·G-6·G-7 · 정본 [FMC-F001·F002](../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md) |
| 상태 | 검증 |

## 과제 요구 → 위치

| 과제 요구 | 위치 | 결과 |
|---|---|---|
| 3. `GET /paths/{equipment_id}/status`(구간별 상태·마지막 수신·원인 구간) | 계약 경로 `GET /api/fmc/equipment/{equipmentId}/path`(getPathStatus) — [`main.py`](../app/services/fmc-data/fmc_data/main.py) · [`path_engine.py`](../app/services/fmc-data/fmc_data/path_engine.py) · [`judge.py`](../app/services/fmc-data/fmc_data/judge.py)(트레이서 그대로) | PASS |
| 3. `GET /alerts` | `GET /api/fmc/alerts`(listAlerts) — ops.alert, 시각 내림차순·설비·기간·상한 필터 | PASS |
| 3. 값 판정 API | `GET /api/fmc/equipment/{equipmentId}/judgement`(getJudgement, 계약의 [제안] 경로) — [`value_model.py`](../app/services/fmc-data/fmc_data/value_model.py)(시제품 E `model.js` 이식) · [`value_judge.py`](../app/services/fmc-data/fmc_data/value_judge.py) | PASS |
| 3. 상태 전이 알람 기록(FMC-F001-AC4) | 적재·판정 Job [`loader.py`](../app/services/fmc-data/fmc_data/loader.py) → [`alerts.py`](../app/services/fmc-data/fmc_data/alerts.py) → ops.alert. 조회 API에는 쓰기 경로 없음(계약) | PASS |
| 3. 단위 테스트(결정적, 외부 의존 가짜) | [`tests/fakes.py`](../app/services/fmc-data/tests/fakes.py) FakeRepo·FixedClock — `uv run pytest` 91 passed · 5 skipped(PG) | PASS |
| 4. JSON 로그(requestId)·`/healthz`·readiness·환경 변수 | [`logjson.py`](../app/services/fmc-data/fmc_data/logjson.py) · `/healthz`(PG 연결 = readiness) · [`config.py`](../app/services/fmc-data/fmc_data/config.py) | PASS |
| 5. 계약 대조 | [`tests/test_contract.py`](../app/services/fmc-data/tests/test_contract.py) — §3 | 불일치 0 |
| [검증] 장애 주입 적중 | [`scripts/hit_test.py`](../app/services/fmc-data/scripts/hit_test.py) · [`tests/test_hit_pg.py`](../app/services/fmc-data/tests/test_hit_pg.py) — §2 | 15/15 · 오탐 0 |
| 시제품 E 판정 시험 이식 | [`tests/test_value_model_e.py`](../app/services/fmc-data/tests/test_value_model_e.py) — §4 | JS 결과표와 글자까지 같음 |

서비스 설명·출처 표(J-6)·실행 방법: [`app/services/fmc-data/README.md`](../app/services/fmc-data/README.md). 버전: [`app/VERSIONS.md`](../app/VERSIONS.md) "fmc-data" 절.

## 1. 실행 명령 → 결과

```bash
cd 실습산출물/1주차/app/services/fmc-data
uv sync                                                        # fastapi 0.162.7 · uvicorn 0.54.0 · pydantic 2.14.3 · psycopg 3.3.9
uv run pytest -q                                               # 91 passed, 5 skipped in 25.12s (skip = PG 적중 5개)
# 시험 전용 DB: 기존 컨테이너 fmc-tracer-pg 안에 새 DB를 만들어 V1__init.sql 적용(트레이서 DB fmc는 건드리지 않음)
docker exec fmc-tracer-pg psql -U fmc -d fmc -c "CREATE DATABASE fmc_data_w1p402"
docker exec -i fmc-tracer-pg psql -U fmc -d fmc_data_w1p402 -v ON_ERROR_STOP=1 -q < ../../platform/data/postgres/V1__init.sql
FMC_DATA_TEST_DSN=postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402 uv run pytest -q   # 96 passed in 200.75s
FMC_DATA_TEST_DSN=… uv run python scripts/hit_test.py --sim <sample> --sim <v1_shift> --sim <v2_swap> --sim <v3_link30> --sim <clean>   # EXIT=0, 84초
# 실제 서버: FMC_PG_DSN=… FMC_CLOCK=data uv run uvicorn fmc_data.main:app --port 8082 → curl 스모크(§5)
docker build -t fmc/fmc-data:0.1.0-w1p402 .                    # 247 MB, uid 10001로 실행, /healthz ok
```

시나리오 입력은 시뮬레이터 정본 코드(`산출물/services/fmc-simulator/src`)를 읽기만 해서 임시 폴더에 만들었다(`--config 산출물/services/fmc-tracer/scenarios/{v1_shift,v2_swap,v3_link30}.yaml`, `sample.yaml`, `sample.yaml --no-anomalies`). 같은 시드로 만든 `sample/manifest.json`은 정본 샘플과 바이트까지 같았다(`cmp` 일치).

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| `uv run pytest` | 통과 | 91 passed · 5 skipped(25.1초), PG 포함 96 passed(200.8초) | §1 명령 출력 |
| 원인 구간 일치율(FMC-NFR-03) | 100% | **15/15 = 100%**(시나리오 3종 11건 + 경로 장애 4종 4건) | §2 |
| 오탐 | 0 | 주기 판정 0/872 · 알람 0건(이상 없는 실행 포함) | §2 |
| 적재 Job 판정 = API 판정 | 차이 0 | 872회 호출 중 0 | §2 `API≠적재 판정` |
| 상태 전이 알람 5항목(FMC-F001-AC4) | 모든 행에 설비·구간·이전·이후·시각 | 43행 전부 채움(`five_items_filled`) — G-7 해소 | §2 · test_alerts.py |
| 되튐 방지(FMC-F001-AC3) | 연속 2회 정상일 때 복귀 | 첫 정상 주기 down 유지, 둘째 ok | test_path_engine.py |
| 값 판정 규칙(F002-AC1~AC3·AC5) | 시제품 E와 같은 결과 | 결과표 18행 JS = Python(diff 없음) | §4 |
| FMC-F002-AC4(서비스 기본값 — 연속 규칙 끔) | 8종 탐지 ≥99%·분류 ≥95%, 40만 매 오경보 ≤20 | 탐지 100%, 분류 98.3~100%, 오경보 2건 | §4 |
| 계약 대조 | 불일치 0 | 경로 5/5 일치 · 응답 코드 초과 0 · 실제 응답 스키마 9건 통과 | §3 |
| JSON 로그·requestId | 모든 요청 줄에 request_id, 응답 헤더로 반환 | 실제 서버 로그 28줄, `smoke-1` 그대로 | §5 |
| 비밀 값 | 로그·코드에 없음 | DSN 비밀번호는 `***`로 가림(test_config) | test_config.py |

## 2. 장애 주입 적중(실제 PostgreSQL 18.7, DB `fmc_data_w1p402`)

경로 장애 4종 = 시제품 E `PATH_FAULTS`(통신 끊김·장비 PC 무응답·수집기 장애·통신 지연)와 같은 종류이며, 시뮬레이터 샘플 A01~A04로 넣었다. 주기마다 API(`GET …/path`, 고정 시계 = 그 주기 시각)를 불러 채점했다.

| 데이터셋 | 이상 | 주입 장애 | 정답(구간·상태) | API 판정 | 감지 지연(초) | ops.alert | 일치 |
|---|---|---|---|---|---|---|---|
| sample | A01 | 수집기 끊김 | COL-01:down | COL-01:down | 25.0 | 기록 00:01:25 | O |
| sample | A02 | 통신(LINK) 끊김 | LINK-03:down | LINK-03:down | 45.0 | 기록 00:04:45 | O |
| sample | A03 | 장비 PC 끊김 | EQP-07:down | EQP-07:down | 25.0 | 기록 00:01:55 | O |
| sample | A04 | 통신(LINK) 지연 | LINK-07:delayed | LINK-07:delayed | 10.0 | 기록 00:03:30 | O |
| v1_shift | A01 | 수집기 끊김 | COL-01:down | COL-01:down | 27.0 | 기록 00:01:40 | O |
| v1_shift | A02 | 통신(LINK) 끊김 | LINK-03:down | LINK-03:down | 54.0 | 기록 00:05:05 | O |
| v1_shift | A03 | 장비 PC 끊김 | EQP-07:down | EQP-07:down | 28.0 | 기록 00:02:05 | O |
| v1_shift | A04 | 통신(LINK) 지연 | LINK-07:delayed | LINK-07:delayed | 17.0 | 기록 00:03:50 | O |
| v2_swap | A01 | 수집기 끊김 | COL-01:down | COL-01:down | 25.0 | 기록 00:03:05 | O |
| v2_swap | A02 | 통신(LINK) 끊김 | LINK-07:down | LINK-07:down | 54.0 | 기록 00:01:55 | O |
| v2_swap | A03 | 장비 PC 끊김 | EQP-03:down | EQP-03:down | 28.0 | 기록 00:05:30 | O |
| v2_swap | A04 | 통신(LINK) 지연 | LINK-03:delayed | LINK-03:delayed | 10.0 | 기록 00:02:10 | O |
| v3_link30 | A01 | 수집기 끊김 | COL-01:down | COL-01:down | 25.0 | 기록 00:01:25 | O |
| v3_link30 | A02 | 통신(LINK) 끊김 | LINK-03:down | LINK-03:down | 25.0 | 기록 00:04:25 | O |
| v3_link30 | A03 | 장비 PC 끊김 | EQP-07:down | EQP-07:down | 25.0 | 기록 00:01:55 | O |

| 데이터셋 | 원인 구간 일치 | 오탐(주기) | 오탐(알람) | 알람 행 | API 호출 | API≠적재 판정 | 적재 / 중복 / 거부 |
|---|---|---|---|---|---|---|---|
| sample | 4/4 | 0/166 | 0 | 11 | 166 | 0 | 6412 / 0 / 0 |
| v1_shift | 4/4 | 0/180 | 0 | 11 | 180 | 0 | 3437 / 0 / 0 |
| v2_swap | 4/4 | 0/180 | 0 | 11 | 180 | 0 | 3508 / 0 / 0 |
| v3_link30 | 3/3 | 0/180 | 0 | 10 | 180 | 0 | 3211 / 0 / 0 |
| clean(이상 없음) | 0/0 | 0/166 | 0 | 0 | 166 | 0 | 8056 / 0 / 0 |

**합계: 원인 구간 일치 15/15 (100%) · 오탐 0 · API≠적재 판정 0 → PASS.** 감지 지연·알람 수(11·11·11·10)·적재 건수는 트레이서 README(2026-11-23) 결과와 같다 — 판정 로직을 바꾸지 않고 옮긴 근거. 같은 묶음 두 번 적재 시 중복 6,412건 무시(가짜 저장소 test_replay_fake).

시뮬레이터 값 이상(샘플 A05~A08)은 값 판정 API로 따로 확인(가짜 저장소, test_replay_fake·test_api):

| 이상 | 주입 | 첫 알람 웨이퍼 | 규칙 | 분류(유사도) | 자동 재인증 |
|---|---|---|---|---|---|
| A06 | EQP-03 W09 HF Vrms −5 V(Sliding) | LOT-03-0001-W09 | sigma5_single | 웨이퍼 단발 이상(0.881) | false |
| A07 | EQP-03 OES 9701 이득 감소 | LOT-03-0001-W10 | sigma5_single | OES 창 오염 의심(0.992) | false |
| A08 | EQP-07 NH3 MFC +0.1 %/s | LOT-07-0001-W12 | sigma5_single | 부품 · MFC(0.927) | false |
| A05 | EQP-07 HTR_PV +0.05 ℃/s | W16(MFC와 겹침) → W18부터 | sigma5_single | 온도 제어 이상(0.776~1.0) | false |

이상 없는 실행(clean)의 값 알람 0건(웨이퍼 21매×2대 판정).

## 3. 계약 대조표

| 엔드포인트 | 계약 | 구현 | 일치 |
|---|---|---|---|
| `GET /api/fmc/alerts` | listAlerts | listAlerts | O |
| `GET /api/fmc/equipment` | listEquipmentStatus | listEquipmentStatus | O |
| `GET /api/fmc/equipment/{equipmentId}/judgement` | getJudgement | getJudgement | O |
| `GET /api/fmc/equipment/{equipmentId}/path` | getPathStatus | getPathStatus | O |
| `GET /healthz` | fmcDataHealth | fmcDataHealth | O |

불일치 0 → PASS. 함께 본 것: info.version 0.1.0 같음, 구현 응답 코드가 계약에 없는 것 0(FastAPI 기본 422 → 400 `BAD_REQUEST`로 바꿈), 실제 응답 9건(200·400·404)이 계약 스키마(필수 필드·타입·열거값) 통과. 과제 문구의 `/paths/{equipment_id}/status`는 계약 경로 getPathStatus로 구현했다(R-9: 공용 계약이 먼저).

## 4. 시제품 E 판정 시험 이식

`점검/model.test.mjs`(node 24개) → `tests/test_value_model_e.py`(같은 시드·같은 합격선). LCG 난수·Box–Muller 호출 순서, JS 왼쪽부터 합(Python 3.12 `sum()`은 보정 합이라 따로 `_lsum`), 정수 키 순서를 그대로 옮겼다. 같은 날 `node --test 점검/model.test.mjs` 출력 표와 pytest 출력 표를 `diff` → **차이 없음**.

| 경우 | 탐지율 | 분류 일치 | 지연 중앙(매) | 오분류 |
|---|---|---|---|---|
| 챔버 상태 이상(막 누적 가속) | 100.0% | 98.3% | 3 | part_heater 17 |
| 히터 열화(출력 상승) | 100.0% | 99.1% | 9 | chamber 9 |
| 온도 제어 이상(PV 상승·출력 하락) | 100.0% | 100.0% | 5 | - |
| NH3 MFC drift | 100.0% | 100.0% | 2 | - |
| 리크(APC 열림·N 367 상승) | 100.0% | 100.0% | 9 | - |
| 매처 이상(반사파 상승) | 100.0% | 100.0% | 5 | - |
| 웨이퍼 단발 이상(Sliding) | 100.0% | 100.0% | 1 | - |
| OES 창 오염(센서 이상) | 100.0% | 100.0% | 2 | - |
| 정상 40만 매 | 오경보 2건 | | | |
| 챔버 상태 재인증(신호 회복) | 통과 100.0% | 더미 중앙 4매 | | |
| 히터 열화(출력 상승)에 재인증(잘못된 조치) | 통과 0.2% | | | |
| NH3 MFC drift에 재인증(잘못된 조치) | 통과 0.0% | | | |
| [변형] 챔버 상태 변형(히터 출력 반, Tune 두 배) | 100.0% | 99.8% | | unknown 1 |
| [변형] 리크 변형(N 367 신호 없음) | 100.0% | 100.0% | | - |
| [변형] MFC 변형(SiH4 유량 하락) | 100.0% | 100.0% | | - |
| [변형] 매처 변형(Tune 하락) | 100.0% | 100.0% | | - |
| [변형] 히터 열화 변형(느리게 0.06 %/매) | 100.0% | 99.0% | | chamber 5 |
| [변형] OES 창 오염 변형(느리게) | 100.0% | 100.0% | | - |

서비스 기본값(연속 3매 규칙 끔 — 정본 AC1·AC2와 계약 `rule` 열거값에 없음)으로 같은 시드를 다시 돌린 결과: 8종 탐지 100%, 분류 98.3~100%(히터 열화 99.2%), 정상 40만 매 오경보 2건 → FMC-F002-AC4 충족(테스트 `test_API_설정_연속규칙_끔…` 9개).

## 5. 실제 서버 스모크(uvicorn 127.0.0.1:8082, `FMC_CLOCK=data`, run_id=hit-sample)

| 호출 | 결과 |
|---|---|
| `GET /healthz` | 200 `{"status":"ok","checks":{"postgres":"ok"}}` |
| `GET /api/fmc/equipment` | EQP-03·EQP-07 worst_state ok, value_alarm true(OES·MFC/온도) |
| `GET …/EQP-03/path` (`X-Request-Id: smoke-1`) | 응답 헤더 `x-request-id: smoke-1`, 3구간 ok·last_seen 00:06:50 |
| `GET …/EQP-03/judgement` | W20 · sigma5_single · OES 창 오염 의심(0.9994) · auto_requalify false |
| `GET /api/fmc/alerts?equipment_id=EQP-03&limit=3` | LINK-03 down→ok · delayed→down · ok→delayed (시각 내림차순) |
| `limit=0` · `EQP-99` | 400 BAD_REQUEST · 404 NOT_FOUND (`request_id` 포함) |
| 지연 | path 20회 중앙 79 ms, 최대 230 ms |
| 로그 | `{"msg":"요청","request_id":"smoke-1","service":"fmc-data","status":200,"duration_ms":284.9,…}` |

Docker 이미지 `fmc/fmc-data:0.1.0-w1p402`(247 MB) 컨테이너에서도 `/healthz` ok·path 200, 실행 사용자 uid 10001 확인.

## 6. 판단·갭(정본 제안 — 정본은 고치지 않음)

| # | 내용 | 처리 |
|---|---|---|
| G-7 | 트레이서 복귀 알람이 hop_id를 비우고 from_state에 `구간:상태` | fmc-data에서 해소: 원인 구간 판정 상태의 전이를 구간마다 한 행(원인 이동 = 해제 행 + 새 원인 행). AC4의 "구간 상태"를 "원인 구간 판정 상태"로 해석 — 정본 AC4 문구 확인 필요 |
| G-2 | bronze.event 없음 | 적재 Job은 event를 읽지 않는다(trace·heartbeat만) |
| G-6 | 값 이상 알람 테이블(ops.value_alert) 없음 | 값 판정은 조회 때 계산만 하고 기록하지 않는다. 테이블 승인 뒤 기록 추가 |
| 제안 | 계약 `Hop.hop_kind` 열거값에 수집기 뒤 단계(stage)가 없다 | Bronze 단계는 판정·원인 지목에는 쓰고 `hops` 배열에서는 뺐다. 계약에 `stage` 추가 제안 |
| 제안 | `run_id` 생략 시 "가장 최근 실행" = max(ingested_ts). 시뮬레이션 재생끼리는 시각이 겹쳐 모호함(스모크에서 EQP-99 404의 run이 hit-v1_shift로 잡힘) | 재생 데이터는 run_id를 명시. 실행 메타 테이블 제안 |
| [가정값] | 값 기준선 = 첫 정상 4매(`FMC_BASELINE_WAFERS`), 판정 단계 DEP 평균, 센서당 표본 6개 이상 | 샘플은 설비당 25매뿐. 5매로 두면 EQP-03은 끊김(A01)으로 W05~W08이 빠져 이상 웨이퍼 W09가 기준선에 들어간다(실측 후 4로 정함) |
| 설계 | 조회 API는 상태를 저장하지 않고 요청마다 판정 창(기본 3600초) 주기를 다시 돌린다 | 적재 Job과 같은 결과(872회 차이 0). 창 경계에서는 되튐 이력이 짧아질 수 있다 |
| 운영 | liveness 경로는 계약에 없다 | `/healthz` = readiness(PG 확인). liveness는 TCP 프로브 권장 |

## 7. 실패·재시도

| 회차 | 무엇 | 원인 | 수정 | 재검증 |
|---|---|---|---|---|
| 1 | `test_복구는_연속_2회_…` 실패 | 테스트 기대가 틀림 — 복구 첫 주기 진단은 보정 ①로 `pending`(hop_id 없음)이 정상 | 구간 상태(down→ok)로 AC3를 보도록 테스트 수정(판정 코드는 그대로) | 통과 |
| 2 | 적중 스크립트 1회 184초 | 조회마다 PG 연결을 새로 열었다 | 스레드별 연결 재사용 | 84초, 결과 같음 |
| — | 원인 구간 일치·오탐·계약 | 첫 실행부터 기준 충족 | — | — |

## 8. 실행하지 않은 것

- k3d 배포·api-gateway 경유 호출(`/api/fmc/**`)·K8s Secret 주입 — 빌드·배포 단계(P6·P7) 몫.
- 실시간(벽시계) 적재 Job 상시 실행 — 1주차는 시뮬레이터 재생 CLI만. 운영 적재(FC-10)는 범위 밖.
- 계약 v0.2 전체 JSON Schema 검사(FMC-F007-AC1) — 적재 Job은 필수 필드 최소 검사만(거부 0건). 전체 검사는 `fmc-validate`.
- 시험 DB `fmc_data_w1p402`(컨테이너 fmc-tracer-pg 안)와 이미지 `fmc/fmc-data:0.1.0-w1p402`는 재실행용으로 남겨 두었다. 지우려면 `DROP DATABASE fmc_data_w1p402` · `docker image rm fmc/fmc-data:0.1.0-w1p402`.
