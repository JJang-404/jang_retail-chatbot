# W1-P4-L01 fmc-simulator·fmc-tracer 학습 가이드 — 가상 설비 데이터가 Bronze까지 가는 길

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L01 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 (갱신: 같은 날 W1-P3-06 Q — 동시 다발 이상·지연 묶음 수신 반영) |
| 입력(근거) | 코드 `app/services/fmc-simulator/`(src·config·contract·sample·tests·README·pyproject), `app/services/fmc-tracer/`(src·scenarios·tests·README·pyproject), `app/scripts/dev-up.sh`, `app/platform/k8s/base/jobs/fmc-load.yaml`, 설계 [`P3_설계/W1-P3-06_모니터링재설계.md`](../../P3_설계/W1-P3-06_모니터링재설계.md) §2·§3-2, [`P3_설계/W1-P3-02_데이터설계서.md`](../../P3_설계/W1-P3-02_데이터설계서.md) §2 |
| 상태 | 초안 |

> 이 문서는 코드 읽기 안내서다. 요구(FMC-Fnnn·AC)는 다시 적지 않는다 — 정본 [`산출물/sdd/01_planning/01_feature/fmc_feature_spec.md`](../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md)를 본다.
> 줄 번호는 2026-11-28 작업 트리 기준이다. 코드가 바뀌면 `grep -n`으로 다시 찾는다.
> 아래에서 `APP` = `jang_retail-chatbot/실습산출물/1주차/app`, `SIM` = `APP/services/fmc-simulator`, `TRC` = `APP/services/fmc-tracer`.

---

## 1. 한 줄 요약과 왜 있나

**한 줄 요약**

- fmc-simulator: 실제 설비 대신 **가짜 설비 데이터**를 계약(데이터 형식 약속) v0.2 모양으로 만든다. 파일로 한 번 만드는 `fmc-sim`과, 벽시계로 끝없이 만드는 `fmc-live` 두 가지가 있다.
- fmc-tracer: 시뮬레이터가 만든 파일을 시간 순서로 다시 흘려서 **PostgreSQL Bronze 적재 → 구간 판정 → 끊긴 구간 진단 → 알림**까지 한 줄로 잇는다. k3d에서는 적재만 하는 Job(`load_job`)으로 쓴다.

**왜 있나**

- 회사 실데이터가 아직 없다. 그래서 "계약이 맞는 데이터"를 먼저 만들어 뒤 단계(적재·판정·화면·챗봇)를 개발한다.
- 실데이터가 오면 시뮬레이터 자리에 변환기만 끼운다. 검사는 같은 `fmc-validate`로 한다(SIM `README.md` "실데이터가 오면").
- 화면 시연은 "처음엔 8대 모두 정상, 사람이 버튼을 눌러야 이상이 생긴다"가 필요했다(W1-P3-06 §1). 그래서 `fmc-live`가 생겼다.

**처음 보는 용어**

| 용어 | 한 줄 풀이 |
|---|---|
| 계약(contract) | 레코드에 어떤 필드가 어떤 형식으로 들어가는지 정한 약속. `SIM/contract/schema.yaml`(JSON Schema) |
| trace | 센서 값 1개 = 레코드 1행. 장비·SVID·값·Lot·웨이퍼·Step이 들어 있다 |
| SVID | 설비가 보고하는 센서 번호(Status Variable ID). 예: 1001 = HF_VRMS, 9701 = SPOES_N367 |
| heartbeat | "나 살아 있다" 신호. 구간마다 정해진 주기로 온다. 끊기면 그 구간이 조용해진다 |
| hop(구간) | 데이터가 지나는 한 칸. 장비 PC(`EQP-0n`) → 통신(`LINK-0n`) → 수집기(`COL-0n`) → Bronze |
| `equipment_alive`·`linktest`·`collector_alive` | 세 구간의 heartbeat 종류. 기대 주기 5초·10초·5초(`config/live.yaml`) |
| Bronze | 받은 원본을 그대로 쌓는 층. 테이블 `bronze.trace`·`bronze.heartbeat` |
| 멱등 | 같은 것을 여러 번 넣어도 결과가 한 번 넣은 것과 같음. `ON CONFLICT (run_id, collect_id) DO NOTHING`으로 지킨다 |
| `collect_id` | 수집 건 ID. `장비:수집기:일련번호12자리` 형식(`contract.py:118`) |
| `collector_seq` | 수집기가 받은 순서대로 매기는 일련번호. 장비마다 1부터, 빈 번호 없이 |
| run_id | 같은 테이블 안의 "실행 이름표". 실시간은 `live`, 적재 Job은 `fmc-load`, 트레이서 기본은 `tracer-sample` |
| `event_ts`·`sent_ts`·`received_ts`·`ingested_ts` | 발생 시각(설비 시계)·보낸 시각(설비 시계)·수집기가 받은 시각(수집기 시계)·DB에 넣은 시각 |
| 스풀링(spooling) | 통신이 끊긴 동안 설비가 보낼 데이터를 큐에 쌓아 두었다가, 다시 붙으면 몰아서 보내는 것 |
| 정상 고정 + 주입 | fmc-live 기본 동작. 8대 모두 정상으로 계속 돌고, `POST /demo/inject`를 받을 때만 이상·끊김이 생긴다 |
| σ(시그마) | 센서의 정상 흩어짐 크기(`config/live.yaml`의 `sd`). "6σ 벗어남" = 정상 흩어짐의 6배만큼 벗어남 |
| DEP | 증착 Step. 레시피 `RCP-SIN-A` = STABILIZE 2초 → DEP 8초 → PURGE 1초 → PUMP 1초 |
| 백필(backfill) | 시작할 때 과거 구간 데이터를 미리 채우는 것. 화면 차트에 이력이 바로 보이게 |

---

## 2. 폴더 구조 (중요 파일만)

```text
app/services/
├── fmc-simulator/
│   ├── pyproject.toml            # 의존성 고정, 명령 3개(fmc-sim·fmc-validate·fmc-live)
│   ├── contract/schema.yaml      # 계약 v0.2(JSON Schema 2020-12). x-contract-version: "0.2"
│   ├── config/
│   │   ├── sample.yaml           # 파일 모드 설정: 설비 2대(EQP-03·07), 이상 8건(A01~A08)
│   │   └── live.yaml             # 실시간 모드 설정: PECVD 8대, 센서 11개, 스풀·첫 매 크기
│   ├── src/fmc_simulator/
│   │   ├── contract.py           # 스키마 읽기·검사, 필드 목록, 시각 변환, collect_id 만들기
│   │   ├── generate.py           # 파일 모드 생성: 정상 실행 → 이상 적용 → 수신 순 정렬·번호
│   │   ├── writers.py            # JSONL·CSV·manifest.json 쓰기(sha256·행 수)
│   │   ├── cli.py                # fmc-sim 진입점
│   │   ├── validate.py           # fmc-validate 진입점(계약 게이트, 실패 = 종료 코드 1)
│   │   ├── live_engine.py        # fmc-live 엔진: 시각만 받아 레코드 생성(DB·HTTP 없음)
│   │   └── live_main.py          # fmc-live 실행기: 벽시계 루프, Bronze 적재, HTTP API
│   ├── sample/                   # fmc-sim 결과(trace·heartbeat·events JSONL + manifest). 커밋 안 함
│   ├── tests/                    # pytest 192개(파일 모드 + fmc-live + 스풀 + 첫 매 크기)
│   └── Dockerfile                # 이미지 기본 CMD = sample 생성 → 계약 검사
└── fmc-tracer/
    ├── pyproject.toml            # 의존성 psycopg만, 명령 fmc-tracer
    ├── src/fmc_tracer/
    │   ├── judge.py              # 구간 판정·끊긴 구간 진단(순수 함수, DB·시계 없음)
    │   ├── db.py                 # DDL, Bronze 멱등 적재, 마지막 수신 시각 조회, ops.alert 기록
    │   ├── replay.py             # 시간 순 재생 루프(적재→판정→진단→알림→status.json), 지도 메타
    │   ├── evaluate.py           # manifest 정답과 진단 비교(맞음·부분·놓침, 감지 지연, 오탐)
    │   ├── cli.py                # fmc-tracer 진입점
    │   └── load_job.py           # k3d Job 진입점: 지우지 않고 같은 입력 2회 적재(멱등 확인)
    ├── scenarios/                # 과적합 확인용 설정 변형 3개(v1_shift·v2_swap·v3_link30)
    ├── tests/                    # test_judge.py 8개(순수) + test_replay_pg.py 5개(PG 필요)
    └── Dockerfile                # 이미지 기본 CMD = load_job
```

---

## 3. 구조도

### 3-1. 모듈 관계

```mermaid
flowchart LR
  subgraph SIM["fmc-simulator"]
    CFGS["config/sample.yaml"] --> CLI["cli.py (fmc-sim)"]
    CLI --> GEN["generate.py simulate()"]
    GEN --> WR["writers.py write_outputs()"]
    WR --> OUT[("sample/ JSONL + manifest.json")]
    OUT --> VAL["validate.py (fmc-validate)"]
    CON["contract.py + contract/schema.yaml"] -.필드·시각·ID.-> GEN
    CON -.검사.-> VAL
    CFGL["config/live.yaml"] --> LM["live_main.py (fmc-live)"]
    LM --> ENG["live_engine.py LiveEngine"]
    CON -.필드·시각·ID.-> ENG
  end
  subgraph TRC["fmc-tracer"]
    RP["replay.py SimRun.read / run()"] --> DB["db.py load / last_seen / add_alert"]
    RP --> JD["judge.py raw_state / diagnose"]
    RP --> EV["evaluate.py"]
    LJ["load_job.py"] --> RP
    LJ --> DB
    TCLI["cli.py (fmc-tracer)"] --> RP
  end
  OUT --> RP
  LM -- "INSERT run_id='live'" --> PG[("PostgreSQL bronze.trace / bronze.heartbeat")]
  DB -- "INSERT run_id='fmc-load' 등" --> PG
  GW["api-gateway /api/demo/**"] -- "HTTP 8090" --> LM
```

- tracer는 simulator 코드를 import하지 않는다. **파일(계약)만** 읽는다(TRC `README.md` 머리).
- fmc-live와 tracer는 서로 부르지 않는다. 같은 Bronze 테이블에 **run_id만 달리해서** 쓴다.

### 3-2. fmc-live 한 번의 흐름 — 8대가 15초마다 웨이퍼 → 주입 → 이상 값·끊김

```mermaid
sequenceDiagram
  autonumber
  participant Web as fmc-web(시연 버튼)
  participant GW as api-gateway
  participant H as live_main Handler
  participant R as LiveRunner.loop (1초마다)
  participant E as LiveEngine
  participant PG as PostgreSQL bronze.*

  loop 1초마다 tick()
    R->>E: advance(now_ms)
    Note over E: 장비마다 next_wafer_ms가 지났으면 _gen_wafer()<br/>웨이퍼 1매 = 98행을 pending 힙에 넣음(15초 주기, 장비 사이 15/8초 엇갈림)
    Note over E: heartbeat 차례가 지났으면 _gen_heartbeat()
    Note over E: received_ts ≤ now 인 레코드를 꺼내 collector_seq·collect_id 붙임
    E-->>R: 계약 레코드 목록
    R->>PG: BronzeWriter.write() INSERT ... ON CONFLICT DO NOTHING
  end

  Web->>GW: POST /api/demo/inject {equipment_id, kind}
  GW->>H: POST /demo/inject (앞 /api 뗌)
  H->>E: inject(eq, kind, now_ms) (runner.lock 안)
  alt 값 이상 A05~A08
    Note over E: 진행 중 웨이퍼가 아직 DEP 전이면 그 웨이퍼부터<br/>(_apply_in_progress), 아니면 다음 웨이퍼부터 값이 바뀜
  else 경로 이상 path:PC·LINK·COL
    Note over E: advance()에서 그 구간을 지나는 레코드를 버림<br/>trace는 스풀에 쌓고 heartbeat는 버림 → 구간이 조용해짐
  else path:delay
    Note over E: 통신 구간 레코드를 붙잡았다가 주입 시각 기준 delay_batch_s(25초) 격자마다 한꺼번에 수신(손실 없음)
  end
  H-->>Web: 200 + /demo/state 내용

  Web->>GW: POST /api/demo/clear {equipment_id?, kind?}
  GW->>H: POST /demo/clear
  H->>E: clear(eq, kind)
  Note over E: kind를 주면 그 주입 하나만, 장비만 주면 그 장비 전부, 둘 다 없으면 전체<br/>붙잡힌 지연 레코드는 해제 즉시 내보냄. 다음 advance()에서 _flush_ready()가 스풀을<br/>원래 순서로 1000건/초 다시 보냄(spooled=true)
```

#### 3-2b. 동시 다발 이상 — 한 장비에 값 이상 둘 + 경로 이상 [최근 변경(W1-P3-06 Q·R, 2026-11-28)]

```mermaid
sequenceDiagram
  autonumber
  participant Web as fmc-web(체크 박스)
  participant E as LiveEngine
  Web->>E: inject(EQP-05, A07)
  Web->>E: inject(EQP-05, A08)
  Note over E: injections에 둘 다 남는다(live_engine.py:318-330)<br/>같은 종류를 다시 넣을 때만 그 주입의 시작 시각 초기화
  Web->>E: inject(EQP-03, path:delay)
  Note over E: advance()가 레코드마다 _value_faults(eq)로 값 이상 전부 적용,<br/>_delay_inj(eq)로 지연 묶음 판단(live_engine.py:356, 368, 619-624)
  Web->>E: clear(EQP-05, A07)
  Note over E: A08만 남음(live_engine.py:332-348)
```

### 3-3. fmc-tracer 한 주기(5초, 시뮬레이션 시각)

```mermaid
flowchart TD
  A["received_ts ≤ t 인 레코드 묶음"] --> B["db.load(): Bronze INSERT, ingested_ts = t"]
  B --> C["db.last_seen(): 구간별 max(received_ts), 장비별 max(ingested_ts)"]
  C --> D["보정 ②: 관측점 쪽 구간이 다시 살아난 시각 이전 침묵은 세지 않음"]
  D --> E["raw_state(): 경과/기대 주기 > 5 → down, > 2 → delayed"]
  E --> F["HopState.update(): 연속 2번 ok여야 정상 복귀"]
  F --> G["diagnose(): 수집기까지는 가장 수집기 쪽 조용한 구간, 그 뒤는 가장 앞 단계"]
  G --> H{"진단이 바뀌었나, pending 아닌가"}
  H -- 예 --> I["db.add_alert(): ops.alert 1행 + 화면 출력"]
  H -- 아니오 --> J["다음 주기"]
  I --> K["--status 있으면 status.json 원자적 교체"]
  J --> K
```

---

## 4. 핵심 모듈·함수 표

### 4-1. fmc-simulator 파일 모드

| 파일:줄 | 이름 | 하는 일 |
|---|---|---|
| `contract.py:14-16` | `SCHEMA_PATH` | 스키마 위치. 환경 변수 `FMC_SCHEMA_PATH`로 바꿀 수 있음 |
| `contract.py:25-29` | `TRACE_FIELDS`·`HEARTBEAT_FIELDS` | v0.1 **필수** 필드 목록. 다른 서비스가 import하므로 바꾸지 않음 |
| `contract.py:56-67` | `producer_fields()` | v0.2 생산자가 내는 필드 전체(필수 + 선택) |
| `contract.py:107-119` | `ms_to_ts()`·`ts_to_ms()`·`make_collect_id()` | 시각 문자열(UTC, 밀리초 3자리, Z) 변환, 수집 건 ID 만들기 |
| `generate.py:37-43` | `PASSES` | 레코드 종류마다 지나는 구간. 끊김은 그 구간이 목록에 있는 레코드에만 걸린다 |
| `generate.py:117-217` | `_equipment_raws()` | 설비 1대의 trace·event. Lot → 웨이퍼 → 레시피 Step, 챔버 세정 주기 |
| `generate.py:220-249` | `_heartbeat_raws()` | 3종 heartbeat를 주기마다 만든다 |
| `generate.py:265-323` | `_value_anomaly()` | 값 이상 4종: `drift`·`step_shift`·`gain_decay`·`mfc_drift` |
| `generate.py:326-383` | `_apply_anomalies()` | 값 이상 → outage(행 삭제) → delay(수신 늦춤) 순서로 적용, 정답표(anomalies) 작성 |
| `generate.py:387-447` | `simulate()` | 전체 실행. 수신 순 정렬(406-410) 뒤 장비마다 일련번호(418-419) |
| `writers.py:43-77` | `write_outputs()` | `trace.jsonl`·`heartbeat.jsonl`·`events.jsonl`(+CSV)·`manifest.json` |
| `validate.py:22-54` | `validate_paths_detail()` | 폴더의 JSONL·manifest를 스키마로 검사, collect_id 중복 검사 |
| `cli.py:24-41` | `main()` | `fmc-sim` 옵션 처리(`--seed`·`--no-anomalies`·`--format`) |

### 4-2. fmc-simulator 실시간 모드(fmc-live)

| 파일:줄 | 이름 | 하는 일 |
|---|---|---|
| `live_engine.py:48-53` | `PASSES` | 파일 모드와 같은 구간 목록(event 없음) |
| `live_engine.py:83-121` | `VALUE_FAULTS` | 값 이상 종류. A05(85-89)·A06(90-94)·A07(95-99)·A08(100-104) + 목록 밖 4종 |
| `live_engine.py:126-131` | `PATH_FAULTS` | 경로 이상 4종과 걸리는 구간 종류(`hop_kind`)·모드(down/delay) |
| `live_engine.py:132` | `SPEC_KINDS` | 설계 §3-2 목록에 있는 8종 |
| `live_engine.py:135-140` | `SPOOL_DEFAULTS` | 스풀 기본값(켜짐, 장비마다 10,000건, `drop_oldest`, 1000건/초) |
| `live_engine.py:162-174` | `equipment_baselines()` | 장비별 기준선 = 평균 + 0.7σ × N(0,1), EQP-05 HTR_OUT +4.5σ |
| `live_engine.py:195-197` | `expected_value()` | 기대값 = 기준선 + 기울기 × 세정 후 매수 |
| `live_engine.py:256-309` | `LiveEngine.__init__` | 장비 8대 상태 만들기. 장비 i의 시작 지연 = i × 15초 / 8(281줄) |
| `live_engine.py:318-330` | `inject()` | 주입. **[최근 변경 Q]** 한 장비에 값 이상(A05~A08)·경로 이상이 여러 종류 함께 걸린다. 같은 종류를 다시 넣으면 그 주입만 시작 시각 새로 |
| `live_engine.py:332-348` | `clear(equipment_id?, kind?)` | **[최근 변경 Q]** kind를 주면 그 주입 하나만(장비를 같이 주면 그 장비의 것만), 장비만 주면 그 장비 전부, 둘 다 없으면 전체. 지연 주입이 풀린 장비의 붙잡힌 레코드는 즉시 방출 |
| `live_engine.py:356-370` | `_value_faults()`·`_down_hops()`·`_delay_inj()` | **[최근 변경 Q]** 그 장비의 값 이상 목록·끊긴 구간 집합·지연 주입 |
| `live_engine.py:334-338` | `affected_equipment()` | `path:COL`이면 같은 수집기를 쓰는 장비 전부 |
| `live_engine.py:355-381` | `head_start()`·`_first_corr()`·`_fault_value()` | 첫 영향 웨이퍼의 대표 센서가 6σ 이상 벗어나게 크기를 맞춤 |
| `live_engine.py:383-396` | `_apply_in_progress()` | 주입 때 진행 중 웨이퍼가 DEP 전이면, 아직 안 나간 표본 값을 고침 |
| `live_engine.py:402-486` | `_gen_wafer()` | 웨이퍼 1매 표본 만들기. 세정 리셋(408-409), Lot ID(410-414), 이상 적용(457-461) |
| `live_engine.py:488-506` | `_gen_heartbeat()` | heartbeat 1건. 종류마다 시각 계산이 다름 |
| `live_engine.py:508-527` | `_record()` | 내부 레코드 → 계약 레코드. 일련번호 +1, 스풀 재전송분에 `spooled`·`spool_delay_s` |
| `live_engine.py:530-572` | `_spool_put()`·`_flush_ready()` | 스풀 넣기(넘침 처리), 끊김이 풀린 장비의 스풀 다시 보내기 |
| `live_engine.py:593-628` | `advance()` | 한 주기 처리의 중심. 생성 → 스풀 재전송 → 수신 시각 지난 것 꺼내며 끊김·지연 적용. **[최근 변경 Q]** 지연은 619-624줄에서 `delay_batch_ms` 격자로 수신 시각을 미룸 |
| `live_engine.py:305-308` | `delay_batch_ms` | **[최근 변경 Q]** `config/live.yaml:32` `delay_batch_s`(25). linktest 기대 주기(10초)의 2배 초과·5배 미만이 아니면 시작 때 `ValueError` |
| `live_engine.py:610-634` | `state()` | `/demo/state` 본문 |
| `live_main.py:45-166` | `BronzeWriter` | INSERT(48-53), 스키마 확인(72-79), 이어 쓰기 지점(81-100), 적재·재시도(109-150), 보존 정리(152-166) |
| `live_main.py:170-243` | `LiveRunner` | 백필(188-198), 1초 tick(200-208), 루프(210-223), `/healthz`(225-237) |
| `live_main.py:247-312` | `make_handler()` | HTTP 경로 처리. `/api/` 접두사 떼기(254-256) |
| `live_main.py:323-393` | `main()` | 옵션·환경 변수, DB 준비, 시작 시각 계산(364-369), 백필 → 서버 → 루프 |

### 4-3. fmc-tracer

| 파일:줄 | 이름 | 하는 일 |
|---|---|---|
| `judge.py:41-45` | `Rules` | 판정 배수: 지연 ×2, 끊김 ×5, 복귀 연속 2번, 보정 ① ×1.5 (모두 가정값) |
| `judge.py:48-57` | `raw_state()` | 경과 ÷ 기대 주기로 ok·delayed·down 결정 |
| `judge.py:61-77` | `HopState.update()` | 되튐 방지(연속 k번 ok여야 복귀) |
| `judge.py:96-132` | `diagnose()` | 끊긴 구간 1개 짚기. 보정 ①(110-124)과 "확인 중(pending)" |
| `db.py:21-63` | `DDL` | `bronze.trace`·`bronze.heartbeat`·`ops.alert` 생성(IF NOT EXISTS) |
| `db.py:82-87` | `reset_run()` | 같은 run_id 행 삭제(시험 재실행용) |
| `db.py:90-113` | `load()` | 멱등 INSERT. (새로 넣은 수, 중복 무시 수) 반환 |
| `db.py:116-132` | `last_seen()` | 구간별 마지막 수신, 장비별 마지막 trace 적재 시각 |
| `replay.py:46-61` | `SimRun.read()` | `trace.jsonl`·`heartbeat.jsonl`·`manifest.json` 읽기, 경로 = topology.path + `BRONZE` |
| `replay.py:82-174` | `run()` | 재생 루프. 보정 ②(120-126), 판정은 시뮬레이션 끝까지만(110) |
| `replay.py:177-220` | `map_metadata()` | 수집 경로 지도 빌드 입력 JSON |
| `evaluate.py:19-64` | `evaluate()` | 정답 비교. outage → down, delay → delayed가 맞음. 값 이상은 범위 밖 |
| `load_job.py:33-48` | `replay_once()` | 지우지 않고 5초 묶음으로 적재 |
| `load_job.py:51-80` | `main()` | N회 재생 뒤 "2회째 새 적재 0 + 중복 0 + trace > 0"이면 PASS |

---

## 5. 데이터 흐름 (코드에 있는 것만)

### 5-1. 파일 모드: fmc-sim → 파일 → (fmc-validate) → tracer/Job → Bronze

1. `fmc-sim --config config/sample.yaml --out sample` → `sample/` 아래 JSONL 3개 + `manifest.json`.
   - `manifest.json`에 설정 전체, `topology`(경로), `anomalies`(넣은 이상 = 정답)가 들어간다(`writers.py:62-74`).
   - 같은 seed면 바이트까지 같은 파일(manifest에 생성 시각이 없음). 테스트 `test_fmc_sim_determinism.py`.
2. `fmc-validate sample` → 하나라도 틀리면 종료 코드 1(`validate.py:68-72`).
3. 적재
   - 로컬: `fmc-tracer --sim-out ../fmc-simulator/sample` → 같은 run_id 행을 먼저 지우고(`replay.py:87`) 재생.
   - k3d: Job `fmc-load` → initContainer가 생성·검사, 본 컨테이너가 `load_job`으로 2회 적재(`fmc-load.yaml:28-42`). 두 컨테이너는 `emptyDir` `/work`로 파일을 넘긴다.
4. tracer는 `events.jsonl`은 읽지 않는다(`replay.py:50`). Bronze에 event 테이블이 없다.

### 5-2. 실시간 모드: fmc-live → Bronze (HTTP로 주입)

| 무엇 | 어디로 | 코드 |
|---|---|---|
| 웨이퍼 1매 98행(trace) | 메모리 힙 `pending` → 수신 시각이 되면 `bronze.trace` | `live_engine.py:402-486`, `advance()` 592-606, `live_main.py:109-150` |
| heartbeat 3종 | 같은 힙 → `bronze.heartbeat` | `live_engine.py:488-506` |
| 적재 시각 `ingested_ts` | 실시간은 tick 시각, 백필은 수신 + 0.5초 | `live_main.py:110-112`, 198, 206 |
| run_id | 기본 `live`. 다른 run_id 행은 건드리지 않음 | `live_main.py:329` |
| DB 실패 시 | 버리지 않고 `backlog`에 두었다가 다음 tick에 다시(최대 30만 건) | `live_main.py:54`, 139-150 |
| 보존 정리 | 1분마다 `received_ts`가 `--retention-min`보다 오래된 `live` 행 삭제 | `live_main.py:152-166`, 216-220 |
| 재시작 이어 쓰기 | DB의 마지막 `collect_id` 번호에서 일련번호를 잇고, 마지막 수신 + 1초부터 백필 | `live_main.py:81-100`, 364-369 |

**시각 계산(trace, `live_engine.py:466-467`)**

- `event_ts` = 참 시각 + 설비 시계 어긋남(`clock_skew_ms`)
- `sent_ts` = `event_ts` + 송신 버퍼(0~30 ms)
- `received_ts` = 참 시각 + 버퍼 + 통신 지연(20~120 ms) — 수집기 시계
- 그래서 판정은 `received_ts`로 한다. 설비 시계가 ±2초 어긋나 있다.

**heartbeat 시각(`live_engine.py:496-501`)**

- `equipment_alive`: 설비 시계, 통신을 거쳐 옴.
- `linktest`: 수집기 시계, 왕복(지연 × 2).
- `collector_alive`: 수집기 자기 신호, 지연 0.

**끊김·지연이 실제로 걸리는 곳 — `advance()` 592-606**

- 레코드를 힙에서 꺼낼 때 그 순간의 주입 상태를 본다.
- 끊긴 구간이 `PASSES`에 있으면: trace + 스풀 켜짐 → `_spool_put()`, 그 밖 → 버리고 `dropped` 셈.
- `path:delay`이고 통신 구간을 지나면(**[최근 변경 Q]**): 수신 시각을 주입 시각 기준 `delay_batch_s`(25초) 격자의 **다음 시각**으로 미루고 힙에 다시 넣음(`delayed=True`로 한 번만, `live_engine.py:619-624`). 같은 격자에 모인 레코드가 한꺼번에 도착하므로 linktest 도착 간격이 25초 = 기대 10초의 2.5배 → fmc-data가 '지연'(×2 초과·×5 미만)으로 읽는다. 이전의 "수신 +15초"는 모든 레코드를 같은 만큼 미뤄 도착 간격이 그대로(10초)라 화면에 안 보였다.

**스풀(`live_engine.py:530-572`)**

- 쌓는 것: trace만. heartbeat는 쌓지 않는다 → 끊김 판정은 그대로 된다.
- 다시 보냄: 장비의 trace 경로가 모두 풀리면, 직전 advance 시각부터 원래 발생 순서로 1000건/초.
- 다시 보낸 레코드: `event_ts`는 원래 값, `sent_ts`·`received_ts`는 새 값, `spooled: true`, `spool_delay_s`.
- 넘침: 장비마다 `max_records`(10,000). `drop_oldest`면 오래된 것, `drop_newest`면 새 것을 버림.
- 메모리에만 있다. fmc-live를 재시작하면 쌓인 것은 사라진다.

---

## 6. 주요 엔드포인트 (fmc-live, 기본 `127.0.0.1:8090`)

- 경로 앞에 `/api`가 붙어도 같다(`live_main.py:254-256`). 게이트웨이는 `/api/demo/**`를 받아 fmc-live로 넘긴다(`api-gateway` `application.yml` 120-125줄 주석·설정).
- 표준 라이브러리 `http.server`다. 인증 없음 → 로컬 전용.

| 메서드 | 경로 | 용도 | 코드 |
|---|---|---|---|
| GET | `/healthz` | 상태. `status`는 마지막 tick이 10초 안이고 DB 오류가 없을 때만 `ok`, 아니면 `degraded`. `db.backlog`·`emitted`·`backfilled`·`spool_pending` | `live_main.py:225-237`, 277-278 |
| GET | `/demo/state` | 주입 목록·장비 8대 현재 Lot/웨이퍼·스풀 수치·주입 가능 종류(`kinds`) | `live_engine.py:610-634`, `live_main.py:239-243` |
| POST | `/demo/inject` | 본문 `{equipment_id, kind}`. 모르는 장비·종류는 400. 성공하면 `/demo/state` 내용 | `live_main.py:289-299` |
| POST | `/demo/clear` | 본문 `{equipment_id?, kind?}` **[최근 변경 Q]** — kind만·장비만·둘 다·둘 다 없음(전체). 모르는 장비는 400. 응답에 `cleared`(해제 건수) | `live_main.py:300-311` |
| 그 밖 | — | 404 `{code: NOT_FOUND}` | `live_main.py:281`, 310 |

**kind 값**

| kind | 종류 | 바뀌는 것(요약) |
|---|---|---|
| `A05` | 값, 웨이퍼 단발 | 첫 영향 웨이퍼 1매의 DEP만 HF_VRMS·HF_LOAD↓, RF_REF_POWER↑ |
| `A06` | 값, 센서 이상 | SPOES_N367이 곱으로 줄어듦(최저 55%) |
| `A07` | 값, MFC | NH3_FLOW가 계단 뒤 매마다 +1.5% |
| `A08` | 값, 온도 제어 | HTR_PV↑·HTR_OUT↓ 드리프트 |
| `path:PC` | 경로, 끊김 | 장비 구간을 지나는 것(trace·`equipment_alive`) 수신 없음 |
| `path:LINK` | 경로, 끊김 | 통신 구간을 지나는 것(+`linktest`) 수신 없음 |
| `path:COL` | 경로, 끊김 | 같은 수집기 장비 전부(COL-01 = 1~4호기, COL-02 = 5~8호기) 수신 없음 |
| `path:delay` | 경로, 지연 | 통신 구간을 지나는 것을 붙잡았다가 `delay_batch_s`(25초)마다 한꺼번에 수신 |
| `chamber`·`heater_aging`·`leak`·`rf_match` | 값, 설계 목록 밖 | 첫 매 크기 보장 없음(느린 변화) |

---

## 7. 설정·환경 변수 (이름만)

**fmc-live (`live_main.py:323-342`)**

| 환경 변수 | 명령줄 | 뜻 |
|---|---|---|
| `FMC_PG_DSN` | — | DB 접속 문자열. `--no-db`가 아니면 필수 |
| `PGPASSWORD` | — | 비밀번호(libpq가 읽음). 값은 K8s Secret에서 가져온다. 문서·로그에 쓰지 않는다 |
| `FMC_LIVE_HOST`·`FMC_LIVE_PORT` | `--host`·`--port` | API 주소 |
| `FMC_LIVE_RUN_ID` | `--run-id` | Bronze run_id |
| `FMC_LIVE_BACKFILL` | `--backfill-wafers` | 장비마다 과거 정상 웨이퍼 수 |
| `FMC_LIVE_RETENTION_MIN` | `--retention-min` | 보존 분 |
| `FMC_LIVE_CONFIG` | `--config` | 설정 파일(기본 `config/live.yaml`) |
| `FMC_LIVE_SPOOL` | `--spool`/`--no-spool` | 스풀 켜기·끄기(`1`·`true`·`yes`·`on`이면 켜짐) |
| — | `--seed`·`--tick-s`·`--reset`·`--no-db`·`--duration-s` | 시드, 루프 주기(기본 1초), 시험용 옵션 |

**공통·기타**

| 이름 | 어디서 | 뜻 |
|---|---|---|
| `FMC_SCHEMA_PATH` | `contract.py:14-16` | 계약 스키마 파일 위치 바꾸기 |
| `FMC_PG_DSN` | `fmc-tracer/db.py:66-67` | tracer 접속. 없으면 로컬 Docker 기본값(포트 55432) |
| `FMC_RUN_ID`·`FMC_DEV_RUN_DIR` | `dev-up.sh:19-20` | dev-up이 fmc-live에 넘기는 run_id, 로그·pid 폴더 |
| Secret `fmc-app-secrets` 키 `POSTGRES_PASSWORD` | `fmc-load.yaml:45-46`, `dev-up.sh:46` | DB 비밀번호 원천(값은 보지 않는다) |

**`config/live.yaml` 주요 키**

- `wafer_period_s`(15) · `clean_every_wafers`(25) · `heartbeat_interval_s` · `latency_ms`
- `spool`(enabled·max_records·overflow·flush_rate_per_s)
- `demo_first_wafer_sigma`(6.0) · `demo_first_wafer_margin_sigma`(1.0) · `delay_batch_s`(25, 20 < 값 < 50)
- `recipe`(Step 4개) · `noise` · `equipment_variation` · `sensors`(11개, `sampling_hz` 다름) · `equipment`(8대, 수집기·시계 어긋남·시작 세정 후 매수)

---

## 8. 실행·시험 방법

근거: SIM `README.md` "실행"·"fmc-live", TRC `README.md` "실행", `pyproject.toml` `[project.scripts]`.

**fmc-simulator 파일 모드**

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/fmc-simulator
uv sync
uv run fmc-sim --config config/sample.yaml --out sample
uv run fmc-validate sample
uv run pytest -v            # 192개 수집(2026-11-28 --collect-only로 셈)
```

**fmc-live 단독(DB 없이 API만 보기)**

```bash
uv run --frozen fmc-live --no-db --duration-s 60
curl -s http://127.0.0.1:8090/healthz
curl -s http://127.0.0.1:8090/demo/state
curl -s -X POST http://127.0.0.1:8090/demo/inject -H 'Content-Type: application/json' \
  -d '{"equipment_id":"EQP-03","kind":"path:LINK"}'
curl -s -X POST http://127.0.0.1:8090/demo/clear -H 'Content-Type: application/json' -d '{}'
```

- DB와 같이 띄울 때는 `bash app/scripts/dev-up.sh`(1주차 폴더에서)를 쓴다. 이 스크립트가 port-forward(PG 15432) → Secret에서 환경 변수 → `fmc-live --backfill-wafers 60 --host 127.0.0.1 --port 8090` 순으로 띄운다(`dev-up.sh:39-56`). 정리는 `dev-down.sh`.

**fmc-tracer**

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/fmc-tracer
uv sync
uv run pytest -v            # 13개. PG에 못 붙으면 통합 5개는 건너뜀
# 로컬 시험 PG가 있을 때(README의 docker run 참고)
uv run fmc-tracer --sim-out ../fmc-simulator/sample --reload-twice
```

**k3d 적재 Job**

```bash
kubectl delete job fmc-load -n fmc-app --ignore-not-found
kubectl apply -f app/platform/k8s/base/jobs/fmc-load.yaml
kubectl logs -n fmc-app job/fmc-load
```

- 순서: `app/scripts/apply-schemas.sh` 다음에 한다(`fmc-load.yaml:6`).

---

## 9. 헷갈리기 쉬운 점·주의

1. **같은 이상 ID, 다른 뜻.** 파일 모드와 fmc-live의 A05~A08은 서로 다르다.

   | ID | `config/sample.yaml`(파일 모드) | `live_engine.py`(fmc-live) |
   |---|---|---|
   | A05 | 히터 온도 `drift`(180줄) | Wafer Sliding 단발(85-89) |
   | A06 | HF_VRMS `step_shift` = 웨이퍼 단발(181-187) | OES 창 오염(90-94) |
   | A07 | SPOES `gain_decay`(188-) | MFC 이상(95-99) |
   | A08 | NH3 `mfc_drift`(195-) | 온도 제어(100-104) |

   - 파일 모드 A01~A04는 경로 이상이고, fmc-live는 경로 이상을 `path:*` 이름으로 쓴다.
2. **A05(fmc-live)는 한 매만 바뀐다.** 주입 목록(`/demo/state` `injected`)에는 해제할 때까지 남지만, 값은 첫 영향 웨이퍼 다음부터 정상이다(`live_engine.py:88` `if n != 0`).
3. **[최근 변경 Q] 값 이상도 여러 종류가 함께 걸린다.** 예전에는 장비당 1개(새로 넣으면 바꿈)였다. 지금은 A07 + A08처럼 종류가 다르면 같이 걸리고, 같은 종류만 다시 넣을 때 그 주입의 시작 시각이 새로 된다(`live_engine.py:318-330`). 해제도 종류별(`/demo/clear {equipment_id, kind}`).
   - 지연(`path:delay`)이 눈에 안 보이던 문제도 고쳐졌다 — 위 `advance()` 설명의 묶음 수신.
4. **`path:COL` 해제는 주입한 장비 ID로.** `clear()`는 "그 장비 ID로 등록된 주입"만 지운다(`live_engine.py:329-332`). EQP-02로 `path:COL`을 넣었다면 EQP-01을 해제해도 EQP-01은 계속 조용하다.
5. **주입 직후 바로 안 보일 수 있다.** 값 이상은 DEP가 시작되는 웨이퍼부터다. 이미 DEP에 들어간 웨이퍼는 다음 웨이퍼부터(`live_engine.py:387`, 420-421). 최대 약 15초 걸린다.
6. **끊김 판정은 heartbeat로, 데이터 손실은 스풀로.** 스풀이 켜져 있으면 끊김 동안 trace는 사라지지 않고 나중에 늦게 온다. heartbeat는 쌓지 않아서 구간이 조용해 보인다. 스풀을 끄면 예전처럼 손실(`test_spool_off_loses_data`).
7. **`/healthz`는 백필 동안 응답이 없다.** `main()`이 백필을 먼저 끝낸 뒤 HTTP 서버를 띄운다(`live_main.py:372-376`). `dev-up.sh`가 60초 기다리는 이유다.
8. **`wafers_since_clean` 표시는 1 작다.** 엔진 안의 `since`는 "다음 웨이퍼 값"이라 `state()`에서 1을 뺀다(`live_engine.py:623`).
9. **세정 trace는 fmc-live에 없다.** 25매마다 반송 시간에 세정이 끝난 것으로 보고 `since`만 0으로(`live_engine.py:408-409`). 파일 모드는 세정 레시피 trace를 낸다(`generate.py:188-197`).
10. **tracer를 `--run-id live`로 돌리지 않는다.** `replay.run()`은 시작할 때 같은 run_id의 `bronze.*`·`ops.alert` 행을 지운다(`replay.py:87`, `db.py:82-87`). 실시간 데이터가 지워진다.
11. **tracer 기본 DB와 클러스터 DB는 다르다.** tracer 기본 DSN은 로컬 Docker(포트 55432, `db.py:19`), fmc-live·dev-up은 k3d PG port-forward(15432).
12. **`load_job`은 지우지 않는다.** 그래서 2회째는 전부 "중복 무시"가 정상이다. 반대로 tracer CLI는 지우고 시작한다.
13. **`config/live.yaml`의 `recipe.transfer_s`(38줄)는 엔진이 읽지 않는다.** 주기는 `wafer_period_s` 15초로만 정해진다(12초 레시피 + 남는 3초).
14. **시각 비교는 `received_ts`.** `event_ts`는 설비 시계라 장비마다 −1.5~+2초 어긋나 있다(`live.yaml` `clock_skew_ms`).
15. **`spooled`·`spool_delay_s`는 계약 밖 필드.** 스키마가 `additionalProperties: true`라 검사는 통과한다. 계약 반영(v0.3)은 남은 일(SIM `README.md` 스풀 표).

---

## 10. 스스로 확인해 볼 질문

| # | 질문 | 답을 찾을 곳 |
|---|---|---|
| 1 | 장비 8대가 동시에 웨이퍼를 시작하지 않게 하는 줄은 어디인가? 장비 사이 간격은 몇 ms인가? | `live_engine.py:281` |
| 2 | 웨이퍼 1매가 왜 98행인가? 센서별 `sampling_hz`와 Step 길이로 직접 세어 보라 | `live_engine.py:432-443`, `config/live.yaml:39-43`, 60-70 |
| 3 | `path:LINK`를 넣으면 `collector_alive`는 계속 오는가? 왜 그런가? | `live_engine.py:48-53`, 595 |
| 4 | 끊김이 풀린 뒤 스풀 레코드의 `collector_seq`에 빈 번호가 생기지 않는 이유는? | `live_engine.py:508-516`(번호는 꺼낼 때 매김), 테스트 `test_fmc_live_spool.py:102` |
| 5 | A06을 주입하면 첫 매가 왜 −4.5σ가 아니라 6σ 이상 벗어나는가? `h` 값은 얼마인가? | `live_engine.py:355-359`, `config/live.yaml:29-30` |
| 6 | fmc-live를 껐다 켜면 `collect_id`가 겹치지 않는 이유는? Lot ID는 어떻게 안 겹치는가? | `live_main.py:81-100`, `live_engine.py:410-414` |
| 7 | 통신이 끊겼는데 설비 heartbeat(5초)가 먼저 늦어 보일 때, tracer는 어떻게 설비가 아니라 통신을 짚는가? | `judge.py:109-124`, 테스트 `test_judge.py:51` |
| 8 | 수집기가 복구된 직후 앞 구간을 끊김으로 잘못 보지 않게 하는 코드는? | `replay.py:120-137` |
| 9 | 같은 샘플을 두 번 적재해도 행이 늘지 않는 근거는 무엇인가? 키는 무엇인가? | `db.py:35`, 99, `load_job.py:76` |
| 10 | `/api/demo/inject`와 `/demo/inject`가 같은 처리로 가는 이유는? | `live_main.py:254-256` |
| 11 | 이상을 넣어도 정상 부분 값이 기준 실행과 같은 이유는? 난수 흐름은 어떻게 나뉘었나? | `live_engine.py:158-159`, 286-292, `generate.py:89-91`, 119-122 |
