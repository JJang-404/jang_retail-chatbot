# fmc-data — 수집 경로 상태·값 판정·알람 조회 (W1-P4-02 C)

| 항목 | 위치 |
|---|---|
| 구성요소·결정 | FC-09 · [ADR-202](../../../../../../산출물/sdd/01_planning/03_architecture/) Python FastAPI · ADR-203 판정은 코드(LLM 없음) |
| 요구 | FMC-F001-AC1~AC4 · FMC-F002-AC1~AC5 · FMC-NFR-03 · (W1-P3-06) FMC-F008-AC3~AC5 · FMC-F010-AC1~AC4 — [`fmc_feature_spec.md`](../../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md) |
| 계약 | [`P3_설계/api/fmc-data.yaml`](../../../P3_설계/api/fmc-data.yaml) 0.3.0 — 경로 14개(0.1.0의 5개 + W1-P3-06 9개) + 0.3.0 동시 다발 이상 필드 |
| 설계 | [`P3_설계/W1-P3-06_모니터링재설계.md`](../../../P3_설계/W1-P3-06_모니터링재설계.md) §3-1 API · §6 전처리 · Q 동시 다발 이상 |
| DDL | [`app/platform/data/postgres/V1__init.sql`](../../platform/data/postgres/V1__init.sql) — bronze.trace·bronze.heartbeat·ops.alert |
| 검증 기록 | [`P4_개발/W1-P4-02_검증_fmc-data.md`](../../../P4_개발/W1-P4-02_검증_fmc-data.md) · [`P4_개발/W1-P3-06_B_fmc-data_검증.md`](../../../P4_개발/W1-P3-06_B_fmc-data_검증.md) |

## 가져온 코드(J-6)

| 파일 | 출처 | 바꾼 것 |
|---|---|---|
| `fmc_data/judge.py` | `산출물/services/fmc-tracer/src/fmc_tracer/judge.py` | 머리 주석 2줄만(로직 글자 그대로) |
| `fmc_data/path_engine.py` | 트레이서 `replay.py` `run()` 설비 루프 | DB 재조회 대신 적재 시각 순 관측 행으로 주기를 다시 돌림(조회 API는 상태 저장 없음) |
| `fmc_data/value_model.py` | `산출물/최종/FMC/시제품_E_모니터링/viewer/model.js` | Python 이식. 연속 N매 규칙은 기본 끔(정본 AC·계약에 없음) |
| `fmc_data/repo.py` | 트레이서 `db.py` `load`·`add_alert`·`reset_run` | 조회 함수 신규 |
| `fmc_data/alerts.py` | 트레이서 `replay.py` 알림 부분 | G-7 수정 — 알람마다 hop_id를 채우고 from/to는 상태 값만 |
| `fmc_data/evaluate.py` | 트레이서 `evaluate.py` | 알람 행 채점 추가 |
| `fmc_data/logjson.py` | 리테일 retrieval-service `main.py` | 서비스 이름 |
| `tests/test_judge.py` · `tests/e_sim.py` · `tests/test_value_model_e.py` | 트레이서 `test_judge.py` · 시제품 E `점검/sim.mjs`·`model.test.mjs` | import 경로·Python 문법 |
| `fmc_data/sql_checker.py` | `app/services/fmc-agent/app/agents/nl2sql/checker.py` | 머리 주석만(규칙 글자 그대로, `diff` 확인) |
| `fmc_data/sql_exec.py` | `app/services/fmc-agent/app/agents/nl2sql/executor.py` | 비동기 → 동기, 오류는 예외, 응답에 elapsed_ms·executed_sql |

## W1-P3-06 추가 모듈

| 파일 | 하는 일 |
|---|---|
| `fmc_data/preprocess.py` | 전처리 엔진(Step·안정화 구간 → 이상치 σ/IQR → 결측 보간/제외 → 리샘플 → 요약값), 점마다 kept·excluded·filled와 사유 |
| `fmc_data/monitor.py` | 라인 현황·장비 8대·센서·추세(기준선 ±3σ, 세정 후 매수 기울기)·trace·TTTM·전처리 설정 저장 |
| `fmc_data/judge_loop.py` | 벽시계 판정 루프(`FMC_JUDGE_LOOP=1`, 5초 — K에서 15 → 5) — 경로 상태 전이·값 이상 상태 전이 → ops.alert, KPI(주입 이력 정답 — 탐지율은 건 단위, 아래 KPI 절), 스냅숏 게시 |
| `fmc_data/path_store.py` | (W1-P3-06 K) 경로 판정 입력을 메모리에 두고 새 행만 읽기 — `path_input`과 같은 PathInput |
| `fmc_data/alerts.py` 아래쪽 | 값 이상 알람 행(hop_id=VALUE, message JSON `{kind, group, text, items}`)과 조회 때 풀기, 계통별 마지막 상태(`value_states`) |

## 실행

```bash
cd 실습산출물/1주차/app/services/fmc-data
uv sync
uv run pytest -q                                   # 단위(가짜 저장소·고정 시계) — DB 없이 돈다
FMC_DATA_TEST_DSN=postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402 uv run pytest -q -m pg   # 장애 주입 적중(실제 PG)
FMC_PG_DSN=postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402 FMC_CLOCK=data \
  uv run uvicorn fmc_data.main:app --host 127.0.0.1 --port 8082 --no-access-log
uv run python -m fmc_data.loader --sim-out <fmc-sim 출력> --run-id demo --reset            # 적재·판정 Job(알람 기록)
```

환경 변수는 [`fmc_data/config.py`](fmc_data/config.py) 머리 표. 포트 8082, 비밀 값은 `FMC_PG_DSN`과 `FMC_RO_PASSWORD`(SQL 창 fmc_ro)에만(K8s Secret).
실시간(fmc-live) 운영 예: `FMC_JUDGE_LOOP=1 FMC_RUN_ID=live FMC_LIVE_URL=http://fmc-live:8090 FMC_RO_PASSWORD=<Secret fmc-ro>`.

## 판정 흐름

```
적재 Job(loader, 5초 주기)  ─ Bronze 추가(멱등) → path_result(t) → 원인 판정이 바뀌면 ops.alert
판정 루프(5초)·조회 API     ─ path_snapshot(판정 시각) : path_store(메모리 + 새 행) → 창(1시간) 안 주기를 다시 돌려 같은 결과.
                               루프가 주기마다 게시, 조회는 TTL(5초) 안이면 그대로 — 검증 P4_개발/W1-P3-06_K_폴링성능_검증.md
값 판정                      ─ DEP 단계 웨이퍼 평균 → 기준선(첫 4매, 루프 25매) → 센서 계통마다: 5σ·4σ 즉시 / EWMA(λ 0.1, L 5)
                               → 코사인 분류(그 계통 편차만, 0.6) → 계통 상태 전이(ok ↔ anomaly, 복귀 = 알람 없는 웨이퍼 연속 FMC_RECOVER_K매)
```

### 동시 다발 이상(W1-P3-06 Q, 계약 0.3.0)

0.2.0까지는 장비마다 값 이상 1건(판정 상태 하나·분류 하나·VALUE 전이 하나)·경로는 원인 구간 1개였다. 지금은 모두 보인다.

| 무엇 | 규칙 | 코드 |
|---|---|---|
| 센서 계통 | rf = HF_VRMS·HF_LOAD·HF_TUNE·RF_REF_POWER · gas = NH3_FLOW·SIH4_FLOW · thermal = HTR_PV·HTR_OUT · vacuum = CHAMBER_PRESSURE·APC_POS · oes = SPOES_N367 | `value_model.GROUPS` |
| 계통별 판정 | 계통마다 Judge 하나(다른 계통 센서는 판정 제외) — 같은 규칙·같은 분류를 그 계통 센서만으로. 알람 난 계통만 초기화, 세정 뒤는 전부 초기화 | `value_judge.judge_groups` |
| 계통별 상태 | 시작 시각(ok → anomaly)·영향 웨이퍼(그 뒤 알람 웨이퍼, 최근 50매)·복귀. 루프와 루프 없는 계산이 같은 규칙 | `value_judge.GroupTrack` |
| ops.alert | 계통마다 전이 1행(hop_id `VALUE`, message JSON 맨 앞 `group`). 재시작 때 (설비, 계통)별 마지막 행으로 되살림. 0.2.0 행은 대표 센서 계통으로 봄 | `alerts.value_alert_row`·`value_states`, `repo.last_alert_states` |
| KPI | 알람 웨이퍼 = 계통 중 하나라도 알람 | `judge_loop._count` |
| 경로 | `faults[]` = 자기 상태가 지연·끊김인 구간 전부(경로 순서, 상류 끊김에 가린 구간은 state unknown·note '확인 불가(상류 끊김)'로 남김). since = 마지막 수신 + 2 × 기대 주기 | `service.faults_list` |
| 장비 행·라인 | `state` 하나(down > delayed > anomaly) + `states[]`·`value_anomalies[]`·`path_faults[]`, `faults_total` | `monitor.equipment_items` |

시험: [`tests/test_concurrent_q.py`](tests/test_concurrent_q.py)(한 장비 gas + thermal, 한 계통 복귀, 경로 구간 2개, 끊김 + 값 이상, 0.3.0 스키마).

### KPI — 탐지율은 건 단위, FP는 웨이퍼 단위(W1-P3-06 R, 계약 0.3.0)

값 이상은 한 매에 튀지 않고 서서히 진행한다(FMC-F008-AC5 개정). 주입 직후 아직 작게 벗어난 웨이퍼까지 '놓쳤다'로 세면
정상 동작이 낮은 탐지율로 보여서, 탐지율만 **주입 건** 기준으로 바꿨다(정본 FMC-F002-AC4 '이상 8종 **각각** 탐지율').

| 값(`GET /api/fmc/line/summary` → `kpi`) | 정의 |
|---|---|
| `fp_rate` | (그대로, 웨이퍼 단위 — 현장 FP% 정의) 정답 '정상'인데 알람 난 웨이퍼 / 정답을 아는 판정 웨이퍼(정상 + 이상) |
| `detection_rate` | `detected_events / injected_events` |
| `injected_events` | 셀 수 있는 주입 건 수. 건 1건 = (설비, 종류, since). 판정 웨이퍼가 1매 이상이고, **탐지됐거나 · 해제됐거나 · 판정 웨이퍼가 `FMC_KPI_EVENT_WAFERS`매(기본 10 = AC5 탐지 기한, A05는 단발이라 1매) 이상**인 건. 방금 주입된 건은 기한 전이라 세지 않는다 |
| `detected_events` | 그중 그 건의 판정 웨이퍼에서 알람이 난 건 |
| `detect_delay_wafers_p50` | 탐지된 건마다 '그 건의 몇 번째 판정 웨이퍼에서 처음 알람이 났나'의 중앙값(1 = 첫 매) |
| `judged_wafers` · `alarm_wafers` · `unknown_truth_wafers` | (그대로) 판정 웨이퍼 · 알람 웨이퍼 · 정답 모름(fmc-live를 못 읽은 주기, 해제 시각 근처·해제 뒤 30초) |

한 장비에 건이 여럿 동시에 켜져 있으면 알람을 어느 건이 냈는지 계약(`equipment_id`·`kind`·`since`)만으로는 가릴 수 없다 →
그 웨이퍼를 포함하는 건 모두에 탐지로 센다(종류 → 센서 계통 지도는 fmc-live 쪽 지식이라 fmc-data에 복제하지 않는다).
코드 `judge_loop._match`·`_events`·`_decidable`, 시험 [`tests/test_judge_loop.py`](tests/test_judge_loop.py).

### 재시작 뒤 값 판정(2026-11-28 실측으로 고친 2건, 계약 0.3.0 `BaselineProgress`)

실측(run_id `live`, 주입은 EQP-04/A06 **1건뿐**): 정상 장비 EQP-03·EQP-06이 영구 알람이었고 `kpi.fp_rate` = 0.259였다.
원인 2개 모두 **프로세스 재시작**에서 나왔다 — `live` 실행은 프로세스를 다시 떠도 이어지지만, fmc-live는 주입 이력을 비우고 다시 뜬다.

| 무엇 | 전 | 후 | 코드 |
|---|---|---|---|
| 되살린 이상 상태의 복귀 | 기준선을 다 배운 뒤에만 복귀가 돌았다 → 기준선 학습(기본 25매)보다 재시작이 잦으면 그 계통은 영원히 `anomaly` | 기준선을 배우는 동안에도 복귀가 돈다. 기준선 후보로 받아들인 웨이퍼(기동 뒤 + 주입 정답 '정상')를 '알람 없는 웨이퍼'로 세어 `FMC_RECOVER_K`매면 `anomaly → ok` 1행 | `judge_loop._recover_unjudged` |
| 기준선 웨이퍼 | 실행 시작(`run_anchor`) 뒤 행으로 바로 배웠다 → **지난 수명에 주입 중이던 웨이퍼**가 섞였다(fmc-live가 주입 이력 없이 떠서 정답이 '정상'으로 보이고, `screen_wafers`는 중앙값 ± 4 × MAD라 후보 전체가 같은 쪽으로 쏠린 드리프트를 못 거른다) → 정상 데이터가 수십 σ(실측 EQP-06 +42.8σ) | **루프가 뜬 뒤에 시작한 웨이퍼**로만 배운다. 기동 전 행은 '정답을 알 수 없음'으로 보고 기준선에서 뺀다(`FMC_LOOP_BASELINE_FROM_START=1`, 기본) | `judge_loop._prestart` |

**대가(재시작 → 첫 판정까지)**: 재시작마다 `FMC_LOOP_BASELINE_WAFERS`매(기본 25매 — 웨이퍼 15초면 약 6분) 동안 값 판정이 없다.
그 사이를 조용히 '정상'으로 보여 주지 않으려고 KPI·값 판정 응답에 `baseline`을 싣는다(계약 `BaselineProgress`).
예전 동작이 필요하면 `FMC_LOOP_BASELINE_FROM_START=0`(즉시 판정, 기준선 오염 위험을 감수).

| 필드 | 뜻 |
|---|---|
| `GET /api/fmc/line/summary` → `kpi.baseline` | `{state, wafers, need, equipment_learning, note}` — `state: learning`이면 `judged_wafers: 0`·알람 0건이 '정상'이라는 뜻이 아니다 |
| `GET /api/fmc/equipment/{id}/judgement` → `baseline` | 그 설비 하나. `learning`이면 `alarm: false`·`anomalies: []`에 `recommended_action`이 `기준선 학습 중 (n/25매) — 판정 전` |

코드 `judge_loop.baseline_status`·`monitor.Monitor.judgement`, 시험 [`tests/test_judge_loop.py`](tests/test_judge_loop.py)
(`test_되살린_이상_상태도_정상_웨이퍼_K매면_복귀한다`·`test_기동_전_웨이퍼는_기준선에_쓰지_않는다`).

### 늦게 도착 = 지연(2026-11-28, FMC-F001-AC1 보충, 계약 0.3.0 `latency_s`)

일정하게 늦게 오는 통신(fmc-live `path:delay`, 통신 구간 레코드 수신 +15초)은 도착 간격이 정상이라 '경과 > 기대 주기 × 2' 규칙으로는 안 보인다.

| 무엇 | 규칙 | 코드 |
|---|---|---|
| 수신 지연 | 구간 heartbeat의 received_ts − event_ts(event_ts는 `record->>'event_ts'`), (실행, 설비, 구간)마다 최근 `FMC_LATENCY_N`(5)건 중앙값 = `latency_s` | `path_engine.HopSeries.latency_at`, `repo.HB_EVENT_TS` |
| 기준 지연 | 판정 창(1시간) 안 그 구간 'N건 중앙값'의 그 주기까지 최소값. 장비 시계 오차(fmc-live clock_skew −1.5~+2초)처럼 일정한 차이를 뺀다. `FMC_LATENCY_BASELINE=0`이면 빼지 않음 | 같은 곳 |
| 판정 | (중앙값 − 기준 지연) > 기대 주기 × `FMC_LATENCY_X`(1.0) → 그 주기 순간 상태 ok → delayed. 이미 지연이면 가장 최근 1건만 늦어도 유지(시작 때 침묵 → 중앙값이 따라잡기까지 깜박임 방지). 끊김(경과 × 5)은 그대로, 늦게 도착으로 끊김을 만들거나 낮추지 않음. `FMC_LATENCY_X=0`이면 끔 | `path_engine.PathTracker.step` |
| 원인·가림 | 원인 후보가 늦게 도착으로만 지연이면 보정 ①(관측점 쪽 생존 확인)을 건너뛴다(조용한 구간이 아님 → '확인 중'으로 미루지 않음). 통신이 늦으면 장비 PC 신호도 같이 늦어 지연 → 장비 PC는 '확인 불가(상류 끊김)'로 가리고 장비 행 state = delayed, 원인 = LINK | 같은 곳, `service.masked_hops` |
| 복귀 | 최근 1건과 중앙값이 모두 정상이면 순간 ok → 되튐 방지 연속 `FMC_RECOVER_K`(2)번 ok에 정상. 시험: 해제(늦은 레코드 즉시 방출) 뒤 20초, 정본 샘플 A04는 지연 끝 뒤 30초(마지막 늦은 레코드 수신 뒤 약 15초) | `judge.HopState` |
| 표시 | `hops[].latency_s`·`faults[].latency_s`, 원인 문장 끝에 '(늦게 도착 — 수신 지연 15초, 기대 주기 10초)', faults since = 지연으로 바뀐 판정 주기 | `service.hops_list`·`faults_list`·`diagnosis_dict` |
| 알람 | 원인 판정(LINK, delayed)이 바뀌면 다른 경로 전이와 같이 ops.alert 1행(판정 루프·적재 Job) | `alerts.AlertRecorder` |

한계: 지연이 판정 창(1시간) 내내 이어지면(또는 재시작 때 이미 지연 중이고 창 안에 정상 기록이 없으면) 기준 지연이 그 지연을 먹어 정상으로 보인다 — 그럴 땐 `FMC_LATENCY_BASELINE=0`.

시험: [`tests/test_latency.py`](tests/test_latency.py).

판정 시각: `FMC_CLOCK=wall`(운영) 또는 `data`(끝난 재생 보기 — 그 실행의 마지막 적재 시각).
