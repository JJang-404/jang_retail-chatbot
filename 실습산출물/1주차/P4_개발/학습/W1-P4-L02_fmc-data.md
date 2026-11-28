# W1-P4-L02 fmc-data 학습 가이드 — 끊김·값 이상 판정 서비스 코드 읽기

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L02 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 (갱신: 같은 날 W1-P3-06 Q — 센서 계통별 판정·동시 다발 이상 반영) |
| 입력(근거) | 코드 [`app/services/fmc-data/`](../../app/services/fmc-data/)(`fmc_data/*.py` 19개·`tests/`·`scripts/hit_test.py`·README·pyproject.toml) · 계약 [`P3_설계/api/fmc-data.yaml`](../../P3_설계/api/fmc-data.yaml) · 설계 [`W1-P3-06_모니터링재설계.md`](../../P3_설계/W1-P3-06_모니터링재설계.md)·[`W1-P3-02_데이터설계서.md`](../../P3_설계/W1-P3-02_데이터설계서.md) · 기동 [`app/scripts/dev-up.sh`](../../app/scripts/dev-up.sh) · DDL [`app/platform/data/postgres/`](../../app/platform/data/postgres/) · 검증 [`W1-P3-06_B_fmc-data_검증.md`](../W1-P3-06_B_fmc-data_검증.md)·[`W1-P3-06_K_폴링성능_검증.md`](../W1-P3-06_K_폴링성능_검증.md) |
| 상태 | 초안 |

> 읽는 법: `파일:줄`은 `app/services/fmc-data/` 기준이다(예: `fmc_data/judge.py:50`). 줄 번호는 2026-11-28 코드 기준 — 코드가 바뀌면 `grep -n`으로 다시 찾는다.
> 요구·결정 정본은 [`산출물/sdd/`](../../../../../산출물/sdd/) — 기능 요구 [`fmc_feature_spec.md`](../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md). 이 문서는 요구를 옮겨 적지 않고 코드만 설명한다.

---

## 1. 한 줄 요약과 이 서비스가 왜 있나

- **한 줄 요약**: PostgreSQL `bronze.*`에 쌓인 heartbeat·trace를 읽어 **수집 경로 끊김**과 **센서 값 이상**을 코드 규칙으로 판정하고, 상태가 바뀌면 `ops.alert`에 남기며, 화면·에이전트가 쓸 조회 API(포트 8082)를 낸다.
- **왜 있나**
  - 화면(fmc-web)·에이전트(fmc-agent)가 "지금 어느 장비가 끊겼나, 어느 구간 탓인가, 값이 이상한가"를 물을 곳이 필요하다.
  - 판정은 LLM이 아니라 **코드**로 한다(`fmc_data/main.py:1` 머리 주석 "판정은 코드(LLM 없음)"). 같은 입력이면 늘 같은 답이 나와야 하기 때문이다.
  - 모든 응답에 `simulated: true`가 붙는다 — 데이터가 시뮬레이터(fmc-live) 가상 데이터라서(`fmc_data/service.py:1`).
- **용어 풀이(코드에 나오는 것만)**

| 용어 | 뜻 |
|---|---|
| FDC | Fault Detection and Classification. 장비 센서 값으로 이상을 찾고 원인을 분류하는 일. 코드에서는 `fdc_item`(센서 목록 응답)·SQL 예시에 나온다 |
| SVID | Status Variable ID. 장비가 보고하는 센서 번호(예: 1004 = HTR_PV 히터 온도). `fmc_data/value_model.py:43` 표 |
| heartbeat | 구간이 살아 있다는 주기 신호. 장비 PC(`equipment_alive`)·통신(`linktest`)·수집기(`collector_alive`) 3종(`fmc_data/repo.py:25`) |
| 구간(hop) | 신호가 지나는 길의 한 칸. 장비 PC → 통신 → 수집기 → Bronze 적재 순서(`fmc_data/judge.py:12`) |
| run_id | 적재 실행 하나를 구분하는 ID. 실시간은 `live`(`fmc_data/config.py:95`) |
| σ(시그마) | 표준편차. 값 판정에서는 센서마다 정해 둔 공칭 σ(`Sensor.sd`)로 나눈 z 점수를 쓴다 |
| z 점수 | (측정값 − 기대값) / σ. 기대값에서 σ 몇 배 떨어졌나 |
| EWMA | 지수가중이동평균. 작은 치우침이 쌓이는 것을 잡는 규칙. λ = 0.1(`fmc_data/value_model.py:99`) |
| TTTM | Tool-To-Tool Matching. 같은 공정 장비끼리 값이 맞는지 비교(`fmc_data/monitor.py:437`) |
| 메달리온 bronze/silver/gold | 원본(bronze) → 정제(silver) → 집계(gold) 단계로 나눈 데이터 층. 지금은 `bronze`만 테이블이 있고 silver·gold는 스키마 자리만 있다(`app/platform/data/postgres/V1__init.sql:60` 주석). SQL 창 허용 스키마는 이 셋 + `ops` |
| 세정 후 매수(wafers_since_clean, since) | 챔버 세정 뒤 처리한 웨이퍼 수. 값이 매수에 따라 정상적으로 기우는 것(기울기)을 기대값에 넣는다 |
| 기준선(baseline) | 장비마다 처음 정상 웨이퍼로 배운 센서 평균 |
| 센서 계통(group) **[최근 변경 Q]** | 값 이상을 따로 판정·추적하는 센서 묶음: rf · gas · thermal · vacuum · oes(`fmc_data/value_model.py:60-67` `GROUPS`) |
| 동시 다발 이상 **[최근 변경 Q]** | 한 장비에서 값 이상 여러 계통·경로 이상 여러 구간이 함께 있는 상태. 전부 응답에 담는다 |
| DEP | 레시피 단계 이름(증착). 값 판정은 이 단계 평균만 쓴다(`FMC_VALUE_STEP`) |

---

## 2. 폴더 구조 (중요 파일만)

```
app/services/fmc-data/
├── README.md              실행 명령·판정 흐름 요약·가져온 코드 출처
├── pyproject.toml         Python 3.12, fastapi·uvicorn·pydantic·psycopg·sqlglot 버전 고정
├── Dockerfile             uvicorn … --port 8082 (포트는 여기서 고정)
├── fmc_data/
│   ├── main.py            FastAPI 앱 조립, 엔드포인트, 오류 → 계약 Error 형식, 요청 ID
│   ├── config.py          환경 변수 → Settings(머리 주석에 변수 표)
│   ├── service.py         FmcData: 실행·판정 시각 결정, 경로 스냅숏, 경로·값 판정 응답
│   ├── monitor.py         화면용 조회: 라인 현황·장비 8대·스냅숏·센서·추세·trace·TTTM·전처리 설정
│   ├── judge_loop.py      판정 루프(5초 스레드): 경로·값 상태 전이 → ops.alert, KPI
│   ├── judge.py           끊김 판정 규칙(순수 함수): raw_state·되튐 방지·원인 구간 diagnose
│   ├── path_engine.py     관측 행으로 판정 창 주기를 다시 돌려 구간 상태 계산
│   ├── path_store.py      경로 판정 입력을 메모리에 두고 새 행만 읽음(폴링 성능)
│   ├── value_judge.py     DB 행 → 웨이퍼 요약 → 값 판정 입력, 기준선 후보 거르기
│   ├── value_model.py     값 판정 규칙(5σ·4σ·EWMA)·원인 분류(코사인)·센서 표
│   ├── preprocess.py      전처리(Step·안정화 → 이상치 → 결측 → 리샘플 → 요약값)
│   ├── alerts.py          상태 전이 알람 행 만들기, 값 이상 알람(hop_id=VALUE) 싣기·풀기
│   ├── repo.py            PostgreSQL 조회·쓰기(연결 풀), Repo 프로토콜
│   ├── sql_checker.py     SQL 창 검사기(SELECT 1문장·허용 스키마·LIMIT)
│   ├── sql_exec.py        SQL 창 실행기(fmc_ro·읽기 전용·5초·1,000행)
│   ├── schema_browser.py  스키마 브라우저(pandas식 head·info·describe·value_counts)
│   ├── loader.py          적재·판정 Job CLI(시뮬레이터 출력 재생 → Bronze → ops.alert)
│   ├── evaluate.py        장애 주입 정답과 판정 결과 채점
│   └── logjson.py         한 줄 JSON 로그 + request_id
├── tests/                 pytest. fakes.py(메모리 가짜 저장소)로 DB 없이 돈다. test_hit_pg.py만 실제 PG
└── scripts/hit_test.py    실제 PG에 재생하며 API 응답을 정답과 맞추는 적중 시험
```

---

## 3. 구조도

### 3-1. 모듈 의존 관계 (import 기준)

```mermaid
flowchart TD
    main["main.py<br/>FastAPI 앱"] --> config["config.py<br/>Settings"]
    main --> logjson["logjson.py"]
    main --> service["service.py<br/>FmcData"]
    main --> monitor["monitor.py<br/>Monitor"]
    main --> judge_loop["judge_loop.py<br/>JudgeLoop"]
    main --> repo["repo.py<br/>PgRepo"]
    main --> sql_exec["sql_exec.py<br/>ReadOnlySql"]
    main --> schema["schema_browser.py"]

    monitor --> service
    monitor --> preprocess["preprocess.py"]
    monitor --> value_judge["value_judge.py"]
    monitor --> value_model["value_model.py"]
    monitor --> path_engine

    judge_loop --> service
    judge_loop --> alerts["alerts.py"]
    judge_loop --> value_judge
    judge_loop --> value_model

    service --> repo
    service --> path_store["path_store.py"]
    service --> path_engine["path_engine.py"]
    service --> judge["judge.py"]
    service --> value_judge
    service --> alerts

    path_store --> path_engine
    path_engine --> judge
    value_judge --> value_model
    repo --> path_engine

    sql_exec --> sql_checker["sql_checker.py"]
    schema --> sql_exec

    loader["loader.py<br/>적재 Job CLI"] --> service
    loader --> alerts
    evaluate["evaluate.py"] --> loader
```

- 위쪽(main·monitor·judge_loop)은 조립·화면용, 아래쪽(judge·path_engine·value_model·preprocess)은 DB 없는 순수 계산이다.
- 순수 계산 모듈은 `tests/`에서 DB 없이 바로 시험한다.

### 3-2. 판정 루프 한 주기와 화면 조회

- 주의: fmc-data는 fmc-live에서 **값을 HTTP로 받지 않는다**. fmc-live가 PostgreSQL `bronze.*`에 직접 쓰고(`app/services/fmc-simulator/src/fmc_simulator/live_main.py`), fmc-data는 그 테이블을 읽는다. fmc-live HTTP(`/demo/state`)는 KPI 정답(지금 주입 중인 이상)을 읽을 때만 부른다(`fmc_data/judge_loop.py:342`).

```mermaid
sequenceDiagram
    autonumber
    participant Live as fmc-live(8090)
    participant PG as PostgreSQL
    participant Loop as JudgeLoop(스레드, 5초)
    participant Svc as FmcData·path_store
    participant Web as fmc-web(화면)
    participant API as Monitor(조회 API)

    Live->>PG: INSERT bronze.heartbeat·bronze.trace (15초마다 웨이퍼 1매)
    Note over Loop: _run() → tick(now) (judge_loop.py:360, 139)
    Loop->>PG: (처음 1번) last_alert_states — 상태 복원 seed()
    Loop->>Live: GET /demo/state (KPI 정답, 1초 제한)
    Loop->>Svc: path_snapshot(now, fresh=True, publish=False)
    Svc->>PG: hb_rows·stage_rows (마지막 적재 시각 − 30초 뒤 행만)
    Svc->>Svc: judge_path — 창 1시간 주기 재생, 경과/기대 주기로 ok·delayed·down, diagnose로 원인 구간
    Svc-->>Loop: PathSnapshot(설비별 PathResult)
    Loop->>Loop: AlertRecorder.observe — 원인(구간, 상태)이 바뀌면 행
    Loop->>PG: value_rows(DEP 단계, 최근 120초 수신분)
    Loop->>Loop: 끝난 웨이퍼만 → z 점수 → 5σ·4σ 2개·EWMA → 코사인 분류
    Loop->>PG: insert_alerts → ops.alert (경로 전이 + VALUE 전이)
    Loop->>Svc: publish_snapshot (알람 쓴 뒤 게시)

    Web->>API: GET /api/fmc/equipment (5초 폴링)
    API->>Svc: path_snapshot() — TTL 5초 안이면 루프 결과 그대로
    API->>PG: last_alert_states(VALUE 상태)·latest_trace(설비별 1행)
    API-->>Web: 장비 8대 state(normal·delayed·down·anomaly)·diagnosis
```

### 3-2b. 값 판정은 센서 계통마다 따로 [최근 변경(W1-P3-06 Q·R, 2026-11-28)]

```mermaid
sequenceDiagram
    autonumber
    participant Live as fmc-live
    participant Loop as JudgeLoop._value
    participant GJ as judge_groups·GroupTrack(계통 5개)
    participant PG as ops.alert
    participant API as Monitor(조회 API)
    participant Web as fmc-web
    Live->>Loop: EQP-05 웨이퍼에 A07(gas)+A08(thermal) 값이 섞여 들어옴
    Loop->>GJ: judge_groups(js, values, ...) — 계통마다 Judge(다른 계통 센서는 excluded)
    GJ-->>Loop: gas 알람 · thermal 알람(계통별 규칙·분류)
    Loop->>PG: VALUE 전이 행 2개(gas, thermal) — message JSON에 group
    Web->>API: GET /equipment
    API-->>Web: states [anomaly], value_anomalies 2건, path_faults []
    Web->>API: GET /equipment/{id}/judgement
    API-->>Web: anomalies [gas, thermal] + 단일 필드(맨 앞 1건, 하위 호환)
```

| 무엇 | 코드 |
|---|---|
| 계통 표 `GROUPS`·`GROUP_OF`·`GROUP_LABEL` | `fmc_data/value_model.py:60-68` |
| 계통 하나만 보는 `Judge`(다른 계통 센서는 excluded) | `fmc_data/value_judge.py:86-89` `group_judge`, `:92` `judge_groups` |
| 계통 상태 추적(ok → anomaly → ok, `since`·`affected`) | `fmc_data/value_judge.py:148-170` `GroupTrack.step` |
| 계통 하나의 7항목 + `group`·`since`·`affected_wafers` | `fmc_data/value_judge.py:185` `anomaly_items` |
| 루프가 계통마다 따로 전이·알람 1행 | `fmc_data/judge_loop.py:269-274` |
| 지금 이상인 계통 전부(\|z\| 큰 순) | `fmc_data/judge_loop.py:290` `value_anomalies()` |
| 알람 행 `hop_id='VALUE'`, message JSON에 `group` | `fmc_data/alerts.py:73` `value_alert_row`, `:125` `value_states`(설비 → 계통 → 마지막 행) |
| 경로 이상 구간 전부(`PathStatus.faults`) | `fmc_data/service.py:209` `faults_list` — 응답 `:254` |
| 장비 행 `states`·`value_anomalies`·`path_faults`, 라인 `faults_total` | `fmc_data/monitor.py:207-223`, `:255` |

---

## 4. 핵심 모듈·함수 표

| 파일:줄 | 이름 | 하는 일 |
|---|---|---|
| `fmc_data/main.py:107` | `create_app` | Settings 읽기 → FmcData·JudgeLoop(켜졌을 때만)·Monitor·ReadOnlySql 조립, 예외 처리기·엔드포인트 등록 |
| `fmc_data/main.py:140` | `request_id_mw` | `X-Request-Id` 받거나 만들고 응답·로그에 싣기 |
| `fmc_data/main.py:309` | `_LazyApp` | `uvicorn fmc_data.main:app`의 실체. 첫 요청(또는 lifespan) 때 앱을 만든다 — import만으로 DB를 건드리지 않게 |
| `fmc_data/config.py:116` | `load_settings` | 환경 변수 → Settings. `FMC_CLOCK`이 wall·data가 아니면 오류 |
| `fmc_data/config.py:97` | `public_dict` | 로그용 설정. DSN 비밀번호·`ro_password`를 가림 |
| `fmc_data/service.py:92` | `FmcData.run_id` | 실행 고르기: 요청 값 → `FMC_RUN_ID` → 최신 실행 |
| `fmc_data/service.py:95` | `FmcData.now` | 판정 시각: wall = 지금, data = 그 실행 마지막 적재 시각 |
| `fmc_data/service.py:103` | `path_result` | DB에서 바로 읽어 판정(캐시 없음). 적재 Job·과거 시각용 |
| `fmc_data/service.py:122` | `path_snapshot` | 설비 전체 경로 판정. TTL 안이면 재사용, 실행마다 잠금 하나로 동시 요청 합치기 |
| `fmc_data/service.py:164` | `diagnosis_dict` | 원인 판정 → 화면 문장. 표시만 '지연'→'끊김 의심'으로 올리는 규칙 포함 |
| `fmc_data/service.py:192` | `masked_hops` | 원인 구간보다 장비 쪽 구간을 '확인 불가(상류 끊김)'로 가릴 목록 |
| `fmc_data/service.py:217` | `path_status` | `GET …/path` 응답 |
| `fmc_data/service.py:253` | `judgement` | `GET …/judgement` 응답(루프 없이 DB 행으로 다시 계산) |
| `fmc_data/judge.py:50` | `raw_state` | 경과/기대 주기 비율로 ok·delayed·down |
| `fmc_data/judge.py:63` | `HopState.update` | 되튐 방지: 연속 `recover_k`번 ok여야 ok로 복귀 |
| `fmc_data/judge.py:98` | `diagnose` | 조용한 구간 중 원인 하나 짚기(+보정 ①) |
| `fmc_data/path_engine.py:108` | `PathTracker.step` | 한 주기 판정. 보정 ②(관측점 쪽이 살아난 시각부터 경과 셈) |
| `fmc_data/path_engine.py:144` | `grid` | 판정할 주기 시각 목록(첫 적재 + k × 5초, 창 1시간) |
| `fmc_data/path_engine.py:156` | `judge_path` | 창 안 주기를 처음부터 다시 돌려 마지막 상태 반환 |
| `fmc_data/path_engine.py:175` | `worst_state` | 구간 중 가장 나쁜 상태(장비 행 색) |
| `fmc_data/path_store.py:101` | `RunPathStore.refresh` | 처음·600초마다 창 전체 다시 읽기, 그 사이는 새 행만 |
| `fmc_data/path_store.py:139` | `RunPathStore.build` | 메모리에서 `PathInput` 만들기. 못 하면 `NEED_DB` |
| `fmc_data/judge_loop.py:124` | `seed` | 재시작 때 `ops.alert` 마지막 행으로 상태 복원 |
| `fmc_data/judge_loop.py:139` | `tick` | 한 주기: 주입 이력 → 경로 스냅숏 → 전이 행 → 값 판정 → 쓰기 → 게시 |
| `fmc_data/judge_loop.py:182` | `_complete` | '끝난 웨이퍼'만 고르기 |
| `fmc_data/judge_loop.py:193` | `_value` | 설비 하나 값 판정(기준선 모으기·판정·anomaly↔ok 전이) |
| `fmc_data/judge_loop.py:305` | `_truth` | KPI용 웨이퍼 정답(이상·정상·모름) |
| `fmc_data/judge_loop.py:333` | `kpi` | 오경보율·탐지율 |
| `fmc_data/value_judge.py:34` | `summarize` | DEP 행 → 웨이퍼별 센서 평균(표본 부족 웨이퍼 제외) |
| `fmc_data/value_judge.py:67` | `screen_wafers` | 기준선 후보 중 튀는 웨이퍼 빼기(중앙값·MAD) |
| `fmc_data/value_judge.py:104` | `judgement` | 조회 API용 값 판정 결과(배너 항목) |
| `fmc_data/value_model.py:75` | `learn_baseline` | 기준선 = (값 − 기울기 × 세정 후 매수)의 평균 |
| `fmc_data/value_model.py:130` | `judge_wafer` | 웨이퍼 1매 판정(5σ·4σ 2개·EWMA) |
| `fmc_data/value_model.py:230` | `classify_detail` | 편차 벡터와 원인 패턴의 코사인 유사도로 원인 분류 |
| `fmc_data/alerts.py:20` | `transition_rows` | 원인 (구간, 상태) 변화 → 알람 행 0~2개 |
| `fmc_data/alerts.py:67` | `value_alert_row` | 값 이상 알람 1행(hop_id=VALUE, message에 JSON 7항목) |
| `fmc_data/monitor.py:144` | `equipment_items` | 장비 8대 행(state·마지막 수신 경과·Lot·Wafer) |
| `fmc_data/monitor.py:341` | `_baseline` | 추세 기준선(정상 웨이퍼 25매) |
| `fmc_data/monitor.py:457` | `_tttm_compute` | 설비 비교: 세정 위치 보정 평균, 나머지 장비 대비 σ 배수 |
| `fmc_data/preprocess.py:121` | `mark` | 전처리 1~4단계(점마다 kept·excluded·filled + 사유) |
| `fmc_data/preprocess.py:187` | `series` | 5단계 리샘플 |
| `fmc_data/repo.py:96` | `PgRepo._pooled` | 연결 풀(최대 4). 넘치면 기다리고, 초과면 503 |
| `fmc_data/repo.py:154` | `path_input` | DB 경로 판정 입력(창 안 행 + 창 앞 요약 1행) |
| `fmc_data/sql_checker.py:63` | `validate_sql` | SQL 창 검사(C1~C7) |
| `fmc_data/sql_exec.py:85` | `ReadOnlySql.run` | 검사 → fmc_ro 접속 → 읽기 전용 트랜잭션 → 늘 ROLLBACK |
| `fmc_data/loader.py:85` | `run` | 시뮬레이터 출력을 5초 주기로 적재·판정·알람 |

---

## 5. 판정 로직

### 5-1. 끊김 판정 (경로, FMC-F001)

- **입력**: `bronze.heartbeat`의 구간별 (적재 시각, 수신 시각, 기대 주기). 기대 주기는 코드 상수가 아니라 **데이터 열** `expected_interval_s`다.
  - 실시간 설정 값(fmc-live `config/live.yaml:11`): 장비 PC 5초 · 통신 linktest 10초 · 수집기 5초.
  - Bronze 적재 단계의 기대 주기 = `FMC_STEP_S`(5초)(`fmc_data/path_engine.py:138`).
- **마지막 수신 시각**: 그 주기까지 적재된 행 중 최대 `received_ts`(`fmc_data/path_engine.py:51`).
- **경과** = 판정 시각 − 마지막 수신 시각.
- **순간 상태**(`fmc_data/judge.py:50`)

  | 조건 | 상태 | 기본 임계(장비 5초 / 통신 10초) |
  |---|---|---|
  | 경과 > 기대 주기 × `FMC_DOWN_X`(5) | down(끊김 의심) | 25초 / 50초 넘게 없음 |
  | 경과 > 기대 주기 × `FMC_DELAYED_X`(2) | delayed(지연) | 10초 / 20초 넘게 없음 |
  | 그 밖 | ok | |
  | 수신 기록 없음 | unknown | |

- **되튐 방지**(`fmc_data/judge.py:69`): delayed·down에서 ok로 갈 때는 ok가 연속 `FMC_RECOVER_K`(2)번 나와야 바꾼다. 나빠질 때는 바로 바꾼다.
- **주기 다시 돌리기**(`fmc_data/path_engine.py:144`, `:156`): 상태를 저장하지 않고, 판정할 때마다 창(`FMC_JUDGE_WINDOW_S` 3,600초) 안의 주기(첫 적재 시각 + k × 5초)를 처음부터 다시 돌려 되튐 방지 이력을 재구성한다. wall 시계면 마지막에 판정 시각에서 한 번 더 본다.
- **원인 구간 고르기**(`fmc_data/judge.py:98`)
  - 경로 = [장비 PC, 통신, 수집기, BRONZE]. 관측점은 수집기.
  - 수집기까지: 조용한 구간 중 **가장 수집기 쪽** 구간이 원인(앞 구간 신호는 그 구간을 지나 오므로 같이 조용해진다).
  - 수집기 뒤(BRONZE): 수집기까지 모두 정상일 때만 본다. 조용한 단계 중 **가장 앞**이 원인.
  - 보정 ①(주기가 다른 구간, `Rules.overdue_x` = 1.5, `fmc_data/judge.py:47`): 장비 heartbeat(5초)가 통신(10초)보다 먼저 늦어 보이는 문제. 수집기 쪽 구간 Y가 자기 주기 × 1.5를 넘겨 조용하면 Y를 짚고, 판단이 안 서면 `pending`("확인 중")으로 알람을 미룬다.
  - 보정 ②(`fmc_data/path_engine.py:111`): 수집기가 꺼진 동안 앞 구간은 관측할 수 없으므로, 앞 구간 경과는 뒤 구간이 다시 살아난 시각부터 센다.
- **화면 표시만 바꾸는 규칙**(판정·알람은 그대로)
  - `masked_hops`(`fmc_data/service.py:192`): 원인 구간보다 장비 쪽에서 나빠 보이는 구간은 `unknown` + "확인 불가(상류 끊김)".
  - `diagnosis_dict`(`fmc_data/service.py:164`): 원인 구간은 아직 `delayed`인데 가린 장비 쪽 구간이 이미 `down`이면 상태·문장을 "끊김 의심"으로 올린다. 예: LINK 끊김 — 장비 heartbeat는 25초 뒤 down, linktest는 50초 뒤에야 down(`fmc_data/service.py:169` 주석).
  - 계약 `hop_kind` 열거값에 '수집기 뒤 단계'가 없어 BRONZE는 `hops` 응답에서 빠진다(`fmc_data/service.py:208`). 판정에는 쓴다.
- **알람 행**(`fmc_data/alerts.py:20`): 원인 (구간, 상태)가 바뀔 때만. `pending`이면 쓰지 않는다.
  - (A, s1) → (A, s2): A 한 행.
  - (A, s1) → (B, s2): A s1→ok, B ok→s2 두 행(같은 시각).
  - (A, s) → 정상: A s→ok 한 행.

### 5-2. 값 판정 (FMC-F002)

- **웨이퍼 값**(`fmc_data/value_judge.py:34`): DEP 단계(`FMC_VALUE_STEP`) 센서별 평균. 센서 11개(`fmc_data/value_model.py:43`) 모두 표본이 기준 이상이어야 판정한다.
  - 기준(센서마다) = min(`FMC_VALUE_MIN_SAMPLES`(6), max(1, ⌊0.75 × 그 센서의 웨이퍼당 최대 표본 수⌋)) — 센서마다 샘플링 주기가 달라서.
- **기대값**(`fmc_data/value_model.py:60`) = 장비 기준선 + 센서 정상 기울기 × 세정 후 매수.
- **기준선**(`fmc_data/value_model.py:75`) = 기준선 웨이퍼들의 (값 − 기울기 × 세정 후 매수) 평균. **평균만 배운다. σ는 배우지 않는다.**
  - 조회 API(`/judgement`·루프 꺼짐): 처음 `FMC_BASELINE_WAFERS`(4)매.
  - 판정 루프: 처음 `FMC_LOOP_BASELINE_WAFERS`(25)매. 처음 2n매 후보에서 튀는 웨이퍼를 뺀다 — 중앙값 ± 4 × max(1.4826·MAD, 공칭 σ) 밖(`fmc_data/value_judge.py:52`, `:67`). 주입 정답이 '이상'·'모름'인 웨이퍼도 뺀다(`fmc_data/judge_loop.py:228`).
- **z 점수**(`fmc_data/value_model.py:118`) = (값 − 기대값) / `Sensor.sd`(공칭 σ, 센서 표의 고정값).
- **규칙**(`fmc_data/value_model.py:130`) — 위에서부터 먼저 걸리는 것

  | 계약 rule | 조건 | 상수 |
  |---|---|---|
  | `sigma5_single` | 센서 하나라도 \|z\| ≥ 5 | `IMMEDIATE = 5`(`:97`) |
  | `sigma4_double` | 같은 웨이퍼에서 센서 2개 이상 \|z\| ≥ 4 | `PAIR = 4`(`:98`) |
  | `run` | 연속 N매 \|z\| > 3 — **기본 끔**(`FMC_RUN_RULE_N=0`) | `K = 3`(`:96`) |
  | `ewma` | \|EWMA(z)\| > L·√(λ/(2−λ)) = 5·√(0.1/1.9) ≈ 1.147 | `LAMBDA = 0.1`, `EWMA_L = 5`(`:99`~`:104`) |

  - EWMA 갱신: `ewma = (1 − λ) × 이전 + λ × z`(`fmc_data/value_model.py:139`).
  - 판정 상태(EWMA 누적)는 (설비, 챔버)마다 따로. 세정 뒤(세정 후 매수가 줄면)와 알람 직후에 초기화(`fmc_data/judge_loop.py:264`).
- **원인 분류**(`fmc_data/value_model.py:230`): 알람 편차 벡터(즉시 = 이번 z, EWMA = EWMA 값)와 원인 패턴(`PATTERNS`, `:207`)의 코사인 유사도 최댓값. 0.6(`MIN_COS`, `:217`) 미만이면 "분류 불가". 분류마다 권장 조치(`RECOMMEND_TEXT`, `:199`)가 정해져 있고 `auto_requalify`는 챔버 상태일 때만 true(대상 여부만 알림, 실행 안 함).
- **값 상태 전이 — [최근 변경 Q] 센서 계통마다 따로**(`fmc_data/judge_loop.py:269-274`, `value_judge.py:148` `GroupTrack`): 계통(rf·gas·thermal·vacuum·oes) 각각이 ok → 첫 알람 웨이퍼에서 anomaly 1행, 그 계통 알람 없는 웨이퍼가 연속 `FMC_RECOVER_K`(2)매면 ok 1행. 웨이퍼마다 쌓지 않는다. 예전에는 장비 하나에 값 상태 하나였다.
  - 계통마다 규칙(5σ·4σ·EWMA·run)·원인 분류(그 계통 센서 편차로 코사인)·시작 시각·영향 웨이퍼가 따로다. 다른 계통 센서는 그 계통 판정에서 제외된다(`value_judge.py:86` `group_judge`).
  - `ops.alert`에는 계통마다 `hop_id='VALUE'` 행이 생기고 message JSON에 `group`이 들어간다(`alerts.py:73-82`). 0.2.0 행(group 없음)은 대표 센서의 계통으로 읽는다(`alerts.py:97`).
- **웨이퍼 '끝남'**(`fmc_data/judge_loop.py:182`): 가져온 웨이퍼 중 가장 새 것이 아니거나, 마지막 DEP 표본 뒤 `FMC_WAFER_SETTLE_S`(2초)가 지남.

### 5-3. 경로 입력 캐시 (path_engine / path_store)

- **왜**(`fmc_data/path_store.py:3`): 요청마다 설비 8대 × 1시간 창을 다시 읽어 폴링이 느리고, 겹친 조회 45개로 PostgreSQL 메모리 부족이 났다(K 검증).
- **어떻게**
  - 실행마다 `RunPathStore` 하나. 처음과 `FMC_PATH_RESYNC_S`(600초)마다 창 전체를 다시 읽는다(`sync`).
  - 그 사이는 (마지막 본 적재 시각 − `OVERLAP_S` 30초) 뒤 행만 읽는다(`fmc_data/path_store.py:96`).
  - 창 + 5초 + `FOLD_MARGIN_S`(300초)보다 오래된 행은 구간별 최대값 1행으로 접는다(`_fold`, `:113`).
  - `build()`는 DB 경로 `repo.path_input()`과 **같은** `PathInput`을 만든다(같음은 `tests/test_path_store.py`가 확인).
- **스냅숏 공유**(`fmc_data/service.py:122`): 판정 루프가 5초마다 새로 만들어 게시하고, 조회 API는 TTL(`FMC_SNAPSHOT_TTL_S` 5초) 안이면 그대로 쓴다. 루프가 돌면 창 전체 다시 읽기는 루프 스레드만 한다(`:149`).

### 5-4. 전처리 (preprocess, 4항목)

- 대상: 웨이퍼 1장 · 센서 1개의 trace. 화면 추세(`/trend`)·trace(`/wafers/{id}/trace`)·TTTM 입력. **값 판정(5-2)에는 쓰지 않는다.**
- 기본값(`fmc_data/preprocess.py:38`): 4개 Step 전체 · 안정화 3초 · ±4σ · 결측 보간 · 1 Hz · 평균.

| 항목 | 코드 | 규칙 |
|---|---|---|
| ① Step·안정화 구간 | `mark` `:121` | 고르지 않은 Step 점 → 제외. Step 시작(그 웨이퍼 모든 센서의 그 Step 첫 시각)부터 `settle_s`초 안 → 제외 |
| ② 이상치·결측 | `_mark_outliers` `:145`, `_mark_missing` `:164` | Step별로 한 번만(n ≥ 3, 반복 제거 없음). sigma = 평균 ± k·표본표준편차(n−1) 밖, iqr = [Q1 − k·IQR, Q3 + k·IQR] 밖 → 제외. 결측은 같은 Step 앞뒤 선형 보간(없으면 제외) 또는 제외 |
| ③ 샘플링 맞춤 | `series` `:187` | Step마다 격자 `Step 시작 + settle_s + k / resample_hz`. 격자 위 점(허용 1 ms + 주기 1%)이 있으면 그대로, 없으면 앞뒤 선형 보간. 남은 점 범위 밖으로 늘리지 않음 |
| ④ 웨이퍼 요약값 | `summarize` `:217` | mean·max·min·slope(초당 최소제곱 기울기) |

- 설정 범위 검사(`fmc_data/preprocess.py:56`): settle 0~600초, k 0 초과 20 이하, resample 0 초과 100 이하(null = 끔). 틀리면 400.
- `PUT /preprocess/config`는 **전체 교체**(빠진 항목은 기본값, `fmc_data/monitor.py:76`).

### 5-5. 화면용 추세·TTTM (monitor)

- 추세 기준선(`fmc_data/monitor.py:341`, `:527`): 그 실행 처음 정상 웨이퍼 `FMC_TREND_BASELINE_WAFERS`(25)매. pre·mean이면 기울기 = 센서 정상 기울기, σ = max(학습 σ, 공칭 σ). 절반(최소 3매)도 안 모이면 baseline null.
- 적색(`flag_rule`, `fmc_data/monitor.py:555`): \|z\| ≥ 5 → `sigma5_single`, 직전 2매와 함께 같은 쪽 \|z\| > 3 → `run3_sigma3`. ±3σ 띠 밖 1매는 띠로만 보이고 적색이 아니다.
- TTTM(`fmc_data/monitor.py:457`): 장비별 최근 `FMC_TTTM_WAFERS`(50)매 → 공통 기울기로 세정 위치 보정 → (보정 평균 − 나머지 장비 평균) / 합친 σ. \|Δσ\| ≥ 3 · 그 장비 10매 이상 · 비교 장비 3대 이상이면 `matching_check` true.

---

## 6. 엔드포인트

- 모든 경로는 계약 [`fmc-data.yaml`](../../P3_설계/api/fmc-data.yaml) **0.3.0**과 대조된다(`tests/test_contract.py`). 형식 오류는 422가 아니라 400 `BAD_REQUEST`(`fmc_data/main.py:156`).
- `run_id`를 안 주면 `FMC_RUN_ID` → 최신 실행(스키마 브라우저만 기본 `live`).

**[최근 변경(W1-P3-06 Q·R, 2026-11-28)] 0.3.0에서 늘어난 응답 필드** — 기존 단일 필드는 그대로이고(하위 호환) 목록 필드만 더해졌다.

| 응답 | 새 필드 | 뜻 | 만드는 곳 |
|---|---|---|---|
| `Judgement` (`/judgement`) | `anomalies[]` | 이상인 계통 전부(`ValueAnomaly` + `group`·`since`·`affected_wafers`), \|z\| 큰 것부터. 단일 필드(`value_anomaly` 등)는 맨 앞 1건 | `monitor.py:260-267`, `value_judge.py:217-227` |
| `PathStatus` (`/path`) | `faults[]` | 자기 상태가 지연·끊김인 구간 전부(경로 순서). 상류 끊김에 가린 구간은 `state=unknown`·`note` '확인 불가(상류 끊김)'로 남김 | `service.py:209` `faults_list`, 응답 `:254` |
| `EquipmentSummary` (`/equipment`) | `states[]` · `value_anomalies[]` · `path_faults[]` | 함께 있는 상태 전부 · 이상 계통 짧은 형식 · 이상 구간. `state`는 여전히 하나(down > delayed > anomaly) | `monitor.py:207-223` |
| `LineSummary` (`/line/summary`) | `faults_total` | 장비 전체 이상 계통 수 + 이상 구간 수 | `monitor.py:255` |


| 메서드 | 경로 | 핸들러 | 용도 |
|---|---|---|---|
| GET | `/api/fmc/line/summary` | `fmc_data/main.py:193` → `monitor.py:201` | 라인 현황: 상태별 대수·최대 수신 지연·오늘 알람(KST 하루)·KPI |
| GET | `/api/fmc/equipment` | `main.py:198` → `monitor.py:189` | 장비 8대 상태·마지막 수신 경과·Lot·Wafer·진단 |
| GET | `/api/fmc/equipment/{equipmentId}/snapshot` | `main.py:203` → `monitor.py:220` | 장비 1대 + 센서별 최근 값·기대값·상태(normal·anomaly·missing 30초) |
| GET | `/api/fmc/equipment/{equipmentId}/sensors` | `main.py:208` → `monitor.py:268` | 센서 목록·샘플링 Hz(최근 2분 중앙값)·FDC 항목 여부 |
| GET | `/api/fmc/equipment/{equipmentId}/trend` | `main.py:213` → `monitor.py:370` | 웨이퍼 요약값 추세 + 기준선 ±3σ(wafers 1~500, 기본 50) |
| GET | `/api/fmc/equipment/{equipmentId}/wafers/{waferId}/trace` | `main.py:220` → `monitor.py:405` | 웨이퍼 1장 trace, pre/raw, 점마다 상태·사유 |
| GET | `/api/fmc/tttm` | `main.py:226` → `monitor.py:437` | 설비 비교(15초 재사용) |
| GET | `/api/fmc/preprocess/config` | `main.py:231` | 전처리 설정 보기 |
| PUT | `/api/fmc/preprocess/config` | `main.py:236` → `monitor.py:75` | 전처리 설정 바꾸기(메모리 + 선택 파일) |
| POST | `/api/fmc/sql` | `main.py:242` → `sql_exec.py:85` | SQL 창(아래 참고) |
| GET | `/api/fmc/sql/examples` | `main.py:247` → `main.py:79` | 회색 예시(`app/data/seed/sql_examples.json`, 없으면 빈 목록) |
| GET | `/api/fmc/schema` | `schema_browser.py:536` | 표·열·jsonb 키·행 수(df.dtypes) |
| GET | `/api/fmc/schema/{table}/head` | `schema_browser.py:541` | 최신 n행(1~100) |
| GET | `/api/fmc/schema/{table}/info` | `schema_browser.py:546` | 열별 Null 수·dtype |
| GET | `/api/fmc/schema/{table}/describe` | `schema_browser.py:551` | 요약 통계 |
| GET | `/api/fmc/schema/{table}/value_counts` | `schema_browser.py:558` | 값별 건수(top 1~100) |
| GET | `/api/fmc/equipment/{equipmentId}/path` | `main.py:257` → `service.py:217` | 구간별 상태·마지막 수신·원인 구간 |
| GET | `/api/fmc/equipment/{equipmentId}/judgement` | `main.py:262` → `service.py:253` | 값 판정 결과(배너 항목) |
| GET | `/api/fmc/alerts` | `main.py:267` → `service.py:262` | 상태 전이 알람(시각 내림차순, limit 1~1000). VALUE 행은 `kind=value`·`value_anomaly`로 풀어 줌 |
| GET | `/healthz` | `main.py:278` | PostgreSQL 연결 확인. 실패면 503 |

### 6-1. `/sql` 쓰기 차단 — 두 겹

- **1겹: 코드 검사기**(`fmc_data/sql_checker.py:63`). 걸리면 DB 접속도 하지 않고 400 `SQL_REJECTED`(`fmc_data/sql_exec.py:86`~`:88`).
  - C1 빈 문자열·파싱 실패 · C2 문장 2개 이상 · C3 최상위가 SELECT(·UNION 등) 아님
  - C4 트리 어디든 INSERT·UPDATE·DELETE·DDL·GRANT·SELECT INTO·FOR UPDATE 등(데이터 변경 CTE 포함)
  - C5 허용 스키마(bronze·silver·gold·ops) 밖·스키마 없는 표(CTE 제외)·다른 DB 접두·FROM 절 함수
  - C6 위험 함수(`pg_*`·`lo_*`·`dblink`·`set_config`·`nextval` 등, `:43`~`:45`)
  - C7 LIMIT이 상수 아님·1,000 초과. LIMIT이 없으면 `LIMIT 1000`을 붙인다
  - 통과하면 sqlglot이 다시 만든 SQL만 실행(검사한 것과 실행하는 것이 같게).
- **2겹: DB 계정 fmc_ro**
  - 계정은 늘 `fmc_ro`. DSN에 다른 계정이 있어도 덮어쓴다(`fmc_data/sql_exec.py:69`).
  - 접속 옵션 `default_transaction_read_only=on`·`statement_timeout=5000`(`:117`), 트랜잭션 첫 문장 `SET TRANSACTION READ ONLY`, `current_user = fmc_ro` 확인, 늘 ROLLBACK(`:94`~`:99`).
  - DB 쪽 권한(`app/platform/data/postgres/grant_ro.sql:37`~`:61`): SELECT만, 읽기 전용 기본값, 5초, `chat` 스키마 접근 없음.
  - 1,001행까지 읽어 1,000행 넘으면 `truncated: true`(`fmc_data/sql_exec.py:102`, `:110`).
- **스키마 브라우저**(`fmc_data/schema_browser.py:11`~`:18` S1~S3): 데이터 조회는 서버가 만든 SQL을 같은 `ReadOnlySql.run`으로 실행. 표·열·jsonb 키는 DB 목록에 있는 것만 받는다. 카탈로그 조회(`information_schema` 등)는 검사기가 막으므로 고정 SQL로 따로 부른다(`_trusted`, `:217`).

---

## 7. 설정·환경 변수

- 정본: `fmc_data/config.py:3`~`:40` 머리 표와 `load_settings`(`:116`). 빈 문자열은 기본값으로 본다(`:121`). 예외: `FMC_STAGE_HOP`은 빈 값이면 Bronze 단계 판정을 끈다(`:136`).
- 비밀 값이 들어올 수 있는 변수는 `FMC_PG_DSN`·`FMC_RO_DSN`(비밀번호 포함 시)·`FMC_RO_PASSWORD`. 값은 K8s Secret에서만 받고 로그에는 가린 값만 쓴다(`public_dict`).

| 변수 | 기본값 | 뜻 |
|---|---|---|
| `FMC_PG_DSN` | `postgresql://fmc@127.0.0.1:55432/fmc` | 조회·알람 쓰기 접속(비밀) |
| `FMC_PG_CONNECT_TIMEOUT_S` | 3 | 접속 제한(초). 넘으면 503 |
| `FMC_PG_POOL_MAX` | 4 | 조회 연결 수 상한 |
| `FMC_PG_STATEMENT_TIMEOUT_MS` | 5000 | 조회 한 문장 제한 |
| `FMC_DATA_PORT` | 8082 | Settings에 읽지만 코드에서 쓰지 않음 — 실제 포트는 uvicorn `--port` |
| `FMC_CLOCK` | wall | 판정 시각. wall = 지금, data = 그 실행 마지막 적재 시각 |
| `FMC_STEP_S` | 5 | 판정 주기 격자·Bronze 단계 기대 주기 |
| `FMC_JUDGE_WINDOW_S` | 3600 | 판정 창(주기를 다시 돌리는 범위) |
| `FMC_DELAYED_X` · `FMC_DOWN_X` · `FMC_RECOVER_K` | 2 · 5 · 2 | 지연·끊김 배수, 복귀 연속 횟수(값 상태 복귀에도 씀) |
| `FMC_STAGE_HOP` | BRONZE | 수집기 뒤 단계 이름(빈 값이면 끔) |
| `FMC_VALUE_STEP` | DEP | 값 판정 단계 |
| `FMC_VALUE_MIN_SAMPLES` | 6 | 센서 표본 기준 상한 |
| `FMC_BASELINE_WAFERS` | 4 | 조회 API 값 기준선 매수 |
| `FMC_RUN_RULE_N` | 0 | 연속 N매 규칙(0 = 끔) |
| `FMC_RUN_ID` | (없음) | 기본 실행. 판정 루프는 비면 `live` |
| `FMC_JUDGE_LOOP` | 0 | 1이면 판정 루프 켬 |
| `FMC_JUDGE_PERIOD_S` | 5 | 루프 주기 |
| `FMC_JUDGE_LOOKBACK_S` | 120 | 루프 값 판정 수신 창 |
| `FMC_LOOP_BASELINE_WAFERS` | 25 | 루프 값 기준선 매수 |
| `FMC_WAFER_SETTLE_S` | 2 | 가장 새 웨이퍼를 '끝남'으로 보는 대기 |
| `FMC_LIVE_URL` | (없음) | fmc-live 주소. KPI 정답(`/demo/state`)용 |
| `FMC_RO_DSN` | (FMC_PG_DSN의 호스트·DB) | SQL 창 접속. 계정은 늘 fmc_ro |
| `FMC_RO_PASSWORD` | (없음) | fmc_ro 비밀번호(비밀, Secret `fmc-ro`) |
| `FMC_SQL_EXAMPLES_FILE` | `app/data/seed/sql_examples.json` | 회색 예시 |
| `FMC_PREPROCESS_FILE` | (없음) | 전처리 설정 저장 파일. 없으면 메모리만 |
| `FMC_TREND_BASELINE_WAFERS` | 25 | 추세 기준선 매수 |
| `FMC_TREND_LOOKBACK_S` | 3600 | 추세·TTTM 수신 창 |
| `FMC_BASELINE_SCAN_S` | 3600 | 기준선 웨이퍼를 실행 시작 뒤 몇 초 안에서 찾나 |
| `FMC_TTTM_WAFERS` | 50 | TTTM 장비별 최근 웨이퍼 수 |
| `FMC_TZ_OFFSET_H` | 9 | '오늘 알람' 하루 경계·진단 문장 시각(KST) |
| `FMC_SNAPSHOT_TTL_S` | 5 | 스냅숏 재사용(0 = 끔, TTTM 재사용도 같이 끔) |
| `FMC_TTTM_TTL_S` | 15 | TTTM 재사용 |
| `FMC_PATH_RESYNC_S` | 600 | 경로 입력 창 전체 다시 읽기 주기 |
| `FMC_LOG_LEVEL` | INFO | 로그 수준 |
| `FMC_SCHEMA_CATALOG_FILE` | `app/platform/data/postgres/schema_catalog.json` | 스키마 설명 원천. config.py가 아니라 `schema_browser.py:185`에서 바로 읽음 |
| `FMC_DATA_TEST_DSN` | (없음) | 시험용. 있으면 `-m pg` 시험·`hit_test.py`가 실제 PG 사용 |

- 실연동 기동 값(`app/scripts/dev-up.sh:57`): `FMC_CLOCK=wall` · `FMC_RUN_ID=live`(기본) · `FMC_JUDGE_LOOP=1` · `FMC_LIVE_URL=http://127.0.0.1:8090`. `FMC_PG_DSN`·`FMC_RO_PASSWORD`는 같은 스크립트가 Secret에서 읽어 환경 변수로만 넘긴다(`:46`~`:51`).

---

## 8. 실행·시험 방법

```bash
cd 실습산출물/1주차/app/services/fmc-data
uv sync
uv run pytest -q                       # DB 없이(가짜 저장소·고정 시계)
```

- 2026-11-28 실행 결과: `244 passed, 5 skipped`(48초). 건너뛴 5개는 `-m pg`(실제 PostgreSQL 필요) 시험.
- 실제 PG 적중 시험(시험 전용 DB, README 기준):

```bash
FMC_DATA_TEST_DSN=postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402 uv run pytest -q -m pg
FMC_DATA_TEST_DSN=… uv run python scripts/hit_test.py --sim <시뮬레이터 출력 폴더>
```

- 서버만 띄우기(끝난 재생 보기, 판정 루프 없음):

```bash
FMC_PG_DSN=postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402 FMC_CLOCK=data \
  uv run uvicorn fmc_data.main:app --host 127.0.0.1 --port 8082 --no-access-log
```

- 적재 Job(시뮬레이터 출력 재생 → Bronze → ops.alert): `uv run python -m fmc_data.loader --sim-out <폴더> --run-id demo --reset`
- 전체 실연동(1주차 폴더에서): `bash app/scripts/dev-up.sh` / 정리 `bash app/scripts/dev-down.sh`
- 손으로 확인해 볼 요청(서버가 떠 있을 때):

```bash
curl -s localhost:8082/healthz
curl -s localhost:8082/api/fmc/equipment | python3 -m json.tool | head -40
curl -s localhost:8082/api/fmc/equipment/EQP-03/path
curl -s -X POST localhost:8082/api/fmc/sql -H 'Content-Type: application/json' \
  -d '{"sql":"DELETE FROM ops.alert"}'          # 400 SQL_REJECTED 가 나와야 정상
```

- 시험 파일 고르기

| 보고 싶은 것 | 시험 파일 |
|---|---|
| 끊김 규칙 | `tests/test_judge.py`, `tests/test_path_engine.py` |
| 메모리 입력 = DB 입력 | `tests/test_path_store.py` |
| 판정 루프 전이·KPI | `tests/test_judge_loop.py` |
| 값 판정(시제품 재현) | `tests/test_value_model_e.py` |
| 전처리 손계산 대조 | `tests/test_preprocess.py` |
| SQL 차단(DB 호출 0회) | `tests/test_sql.py` |
| 계약 대조 | `tests/test_contract.py` |
| 루프 ↔ 추세·TTTM 정합 | `tests/test_consistency_o.py` |

---

## 9. 헷갈리기 쉬운 점·주의

- **fmc-live에서 값을 HTTP로 받지 않는다.** 값·heartbeat는 PostgreSQL `bronze.*`로 온다. `FMC_LIVE_URL`은 KPI 정답용뿐 — 없어도 판정은 돈다(KPI 정답만 '모름').
- **판정 시각 두 가지.** `FMC_CLOCK=wall`이면 지금, `data`면 그 실행 마지막 적재 시각. 끝난 재생을 wall로 보면 모든 구간이 down이 된다.
- **값 기준선 매수가 세 군데 다르다.** 조회 API `/judgement`(루프 꺼짐) 4매 · 판정 루프 25매 · 추세 25매(`fmc_data/config.py:15`, `:23`, `:30`). README "기준선(첫 4매)"(README.md:58)는 조회 API 쪽 이야기다.
- **값 판정 σ와 추세 σ가 다르다.** 값 판정 z는 센서 표의 공칭 σ로 나눈다(`fmc_data/value_model.py:119`). 추세 z는 max(학습 σ, 공칭 σ)(`fmc_data/monitor.py:549`).
- **값 판정 '평균'과 추세 pre·mean '평균'이 다르다.** 값 판정은 DEP 단계 원본 평균, 추세 pre는 전처리 결과(기본 4 Step 전체·안정화 제외·이상치 제외) 평균이다.
- **추세 적색 규칙 `run3_sigma3`은 판정 루프에 없는 규칙이다.** 루프는 연속 규칙을 끈다(`FMC_RUN_RULE_N=0`). 그런데 `flag_rule` 설명은 "판정 루프 값 규칙과 같은 뜻"이라고 적혀 있다(`fmc_data/monitor.py:19`, `:556`).
- **화면 상태와 ops.alert 상태가 다를 수 있다.** `diagnosis_dict`는 표시만 'delayed'를 'down'으로 올린다. ops.alert에는 원래 판정(delayed)이 남는다(`fmc_data/service.py:170` 주석).
- **`pending`은 알람이 아니다.** 원인 구간을 확정하지 못한 '확인 중' 상태. 알람 행을 만들지 않는다(`fmc_data/alerts.py:22`).
- **[최근 변경 Q] 장비 하나에 이상이 여럿이어도 `state`는 하나다.** 여럿은 `states[]`·`value_anomalies[]`·`path_faults[]`에서 본다. 예전 가이드의 "장비마다 값 이상 1건" 설명은 더는 맞지 않는다(계통마다 1건).
- **`/judgement`는 루프 결과를 읽지 않는다.** 요청마다 DB 행으로 다시 계산한다(`fmc_data/service.py:248`). 장비 8대 화면의 `value_alarm`은 루프가 켜져 있으면 ops.alert VALUE 행에서 읽는다(`fmc_data/monitor.py:151`). 두 값이 어긋날 수 있다(기준선 4매 vs 25매).
- **Bronze 단계는 `hops` 응답에 없다.** 계약 열거값에 없어서 뺀다. 원인 지목(diagnosis)에는 나올 수 있다.
- **`value_model.py`의 `judge_path`·`HB`(15초)는 서비스에서 쓰지 않는다.** 시제품 시험 재현용이다(`fmc_data/value_model.py:268` 주석). 서비스 끊김 판정은 `judge.py`.
- **`judge.py`는 트레이서 정본의 복사본이다.** 규칙을 바꾸려면 정본부터 고친다(`fmc_data/judge.py:2`).
- **`SEVERITY` 표가 두 개다.** `judge.py:39`(pending 없음)와 `path_engine.py:28`(pending 포함, 값이 1씩 밀림). `worst_state`는 path_engine 것을 쓴다.
- **단일 워커 전제.** 스냅숏·전처리 설정·판정 루프 상태가 프로세스 메모리에 있다. 워커를 여러 개 띄우면 각자 다른 상태를 갖는다.
- **보존 삭제와 메모리 차이.** fmc-live가 오래된 행을 지워도 메모리(path_store)에는 접힐 때까지 남는다 — 1시간 넘게 조용한 구간의 '마지막 수신'만 DB 경로와 다를 수 있다(`fmc_data/path_store.py:18`).

---

## 10. 스스로 확인해 볼 질문

| # | 질문 | 답을 찾을 곳 |
|---|---|---|
| 1 | 통신(linktest 10초)이 끊기면 장비 행은 몇 초 뒤 down이 되나? 원인 구간 LINK 자체는 몇 초 뒤 down인가? 5초 판정 격자 때문에 최대 몇 초 늦을 수 있나? | `fmc_data/judge.py:50`, `fmc_data/path_engine.py:144`, `fmc_data/service.py:169` |
| 2 | 끊김이 풀렸는데 화면이 바로 ok가 되지 않는 이유는? 몇 주기 기다리나? | `fmc_data/judge.py:69`~`:79`, `fmc_data/config.py:64` |
| 3 | 수집기가 꺼졌을 때 장비 PC·통신 구간이 '확인 불가'로 보이는 이유와, 판정 자체는 바뀌지 않는다는 근거는? | `fmc_data/service.py:192`, `:207` |
| 4 | EWMA 한계 1.147은 어떻게 나오나? z가 매번 +0.3이면 몇 매째 알람이 나나? | `fmc_data/value_model.py:99`~`:104`, `:139` |
| 5 | 값 판정 z 점수의 분모 σ는 학습값인가, 고정값인가? 추세 z와 무엇이 다른가? | `fmc_data/value_model.py:118`, `fmc_data/monitor.py:527` |
| 6 | 판정 루프 기준선에서 빼는 웨이퍼 기준 두 가지는? | `fmc_data/value_judge.py:52`~`:75`, `fmc_data/judge_loop.py:204`~`:241` |
| 7 | `POST /api/fmc/sql`에 `WITH d AS (DELETE FROM ops.alert RETURNING *) SELECT * FROM d`를 보내면 어느 검사에서 막히나? DB 접속은 일어나나? | `fmc_data/sql_checker.py:81`~`:83`, `fmc_data/sql_exec.py:85`~`:92`, `tests/test_sql.py` |
| 8 | 판정 루프를 재시작해도 같은 알람을 다시 쓰지 않게 하는 곳은? | `fmc_data/judge_loop.py:124`, `fmc_data/repo.py:311` |
| 9 | 원인 구간이 EQP에서 LINK로 바뀌면 ops.alert에 몇 행이 들어가나? | `fmc_data/alerts.py:20`~`:38`, `tests/test_alerts.py` |
| 10 | 조회 API가 동시에 10개 와도 경로 판정을 한 번만 계산하는 장치는? | `fmc_data/service.py:122`~`:140`, `tests/test_path_store.py` |
| 11 | 전처리 설정을 바꾸면 추세 기준선 캐시가 왜 다시 계산되나? | `fmc_data/preprocess.py:52`, `fmc_data/monitor.py:348` |
