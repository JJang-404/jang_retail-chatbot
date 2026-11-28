# fmc-simulator — FMC 가상 설비 데이터 시뮬레이터

> **복사본(W1-P4-01, J-6)**: 원본 `산출물/services/fmc-simulator/`(저장소 커밋 a5298f1 시점의 작업 트리, 2026-11-27 복사)을 그대로 옮겼다. 원본은 고치지 않는다.
> 뺀 것: `sample/`(생성 결과 4.6 MB — `uv run fmc-sim --config config/sample.yaml --out sample`로 다시 만들면 원본과 바이트까지 같다(2026-11-27 `cmp` 확인). `.gitignore`로 커밋하지 않음. k3d Job도 같은 설정·seed로 만든다). 더한 것: `Dockerfile`·`.dockerignore`·`.gitignore`. k3d 실행은 `app/platform/k8s/base/jobs/fmc-load.yaml`.


FMC 설비 데이터 계약 **v0.2** 형식으로 대략적인 가상 설비 데이터를 만든다. 값의 정확도가 아니라 **계약이 맞는 데이터**를 만드는 것이 목적이다 — 실데이터가 오면 이 시뮬레이터 자리에 변환기만 끼운다.

- 계약 설명: [`산출물/최종/FMC/FMC_데이터계약.md`](../../최종/FMC/FMC_데이터계약.md)
- 기계 판독 계약: [`contract/schema.yaml`](contract/schema.yaml) (JSON Schema 2020-12)
- 모든 행 `is_simulated: true`. 실제 장비·회사 데이터가 아니다.

## 실행

Python 3.12, uv 0.13.8. 의존성은 `pyproject.toml`에 정확한 버전으로 고정하고 `uv.lock`으로 잠갔다(v0.2에서 새 의존성 없음).

```bash
cd 산출물/services/fmc-simulator
uv sync
uv run fmc-sim --config config/sample.yaml --out sample          # 샘플 1회분(JSONL + manifest)
uv run fmc-validate sample                                        # 계약 게이트 — 실패면 종료 코드 1. v0.1 출력도 같은 명령으로 검사
uv run pytest -v                                                  # 테스트 135개(fmc-live 25 + 스풀 13 + 이상 진행 속도 42 포함, 2026-11-28)
```

옵션: `--seed N`(설정의 시드 덮어쓰기), `--no-anomalies`(정상 실행만), `--format jsonl,csv`(CSV도, `source`는 `source_kind` 등으로 펼침).

패키지(생성기) 버전은 **0.1.0 그대로**다 — `fmc-fdc-lab`이 `fmc-simulator==0.1.0`으로 고정해 두어 올리면 그쪽 잠금이 깨진다. 계약 버전(0.2)은 `schema.yaml`의 `x-contract-version`과 레코드 `schema_version`으로 따로 간다.

## fmc-live — 실시간 모드 (W1-P3-06 담당 A, 2026-11-27 추가)

PECVD 8대(EQP-01~08)가 **벽시계**로 장비마다 15초에 웨이퍼 1매(15/8초씩 엇갈림)를 처리하며 계약 v0.2 trace·heartbeat를
클러스터 PostgreSQL `bronze.trace`·`bronze.heartbeat`에 `run_id='live'`, `is_simulated=true`로 넣는다. **기본은 8대 모두 정상, 끝없이.**
이상·끊김은 시연 API로 주입할 때만 생긴다. 설계: [`P3_설계/W1-P3-06_모니터링재설계.md`](../../../P3_설계/W1-P3-06_모니터링재설계.md) §2·§3-2.

```bash
# 1주차/app/services/fmc-simulator 에서. 비밀번호는 환경 변수로만(R-3) — 명령줄·로그에 쓰지 않는다
kubectl port-forward -n fmc-store svc/postgresql 15432:5432 &
export PGPASSWORD="$(kubectl get secret -n fmc-app fmc-app-secrets -o 'jsonpath={.data.POSTGRES_PASSWORD}' | base64 -d)"
export FMC_PG_DSN="postgresql://postgres@127.0.0.1:15432/fmc"     # 비밀번호를 DSN 안에 넣어도 된다(dev-up.sh 방식)
uv run --frozen fmc-live --backfill-wafers 60                     # 장비마다 과거 정상 60매(15분) 먼저 채우고 실시간
```

| 옵션(환경 변수) | 기본 | 뜻 |
|---|---|---|
| `FMC_PG_DSN` | (필수) | 접속 DSN. `--no-db`면 필요 없음 |
| `--host`(`FMC_LIVE_HOST`) · `--port`(`FMC_LIVE_PORT`) | `127.0.0.1` · `8090` | 시연 API(로컬 전용) |
| `--backfill-wafers`(`FMC_LIVE_BACKFILL`) | 0 | 시작 때 장비마다 만들 과거 정상 웨이퍼 수(차트 이력). DB에 이미 `live` 행이 있으면 마지막 수신 뒤부터만 채운다 |
| `--retention-min`(`FMC_LIVE_RETENTION_MIN`) | 60 | `run_id='live'` 행 중 수신이 이보다 오래된 것을 1분마다 삭제. 약 19만 trace 행/시간, 실측 약 1.4 KB/행(색인 포함) → 60분 약 270 MB. 120분이면 약 550 MB(PG PVC 2 Gi) |
| `--run-id`(`FMC_LIVE_RUN_ID`) | `live` | 다른 run_id 행은 건드리지 않는다 |
| `--config`(`FMC_LIVE_CONFIG`) · `--seed` | `config/live.yaml` · 42 | 센서·장비 설정 |
| `--spool` / `--no-spool`(`FMC_LIVE_SPOOL=1|0`) | 설정 `spool`(켜짐) | 끊김 동안 trace를 쌓았다가 복구 뒤 다시 보냄(아래 §스풀) |
| `--reset` · `--no-db` · `--duration-s` | — | 시험용: 시작 때 `live` 행 삭제 / DB 없이 생성만 / N초 뒤 종료 |

API(경로 앞에 `/api`가 붙어도 같다 — 게이트웨이가 접두사를 넘겨도 되게):

| 메서드·경로 | 내용 |
|---|---|
| `GET /healthz` | `{status:'ok'|'degraded', last_tick_age_s, db:{ok, backlog, written}, emitted, backfilled}` |
| `GET /demo/state` | `{running, wafer_period_s:15, drift_rate_scale:1, injected:[{equipment_id, kind, since, label, …}], equipment:[8대 현재 Lot·웨이퍼·세정 후 매수·spool_pending·spool_buffered_total·spool_flushed_total·spool_overflow_dropped·last_flush], spool:{enabled, max_records, overflow, flush_rate_per_s, pending_total}, last_flush:{equipment_id, count, seconds, at, oldest_event_ts, max_delay_s}, kinds:[…]}` |
| `POST /demo/inject` `{equipment_id, kind}` | 값 이상 `A05`·`A06`·`A07`·`A08`, 경로 `path:LINK`·`path:PC`·`path:COL`·`path:delay`. 모르는 장비·종류는 400. 한 장비에 값 이상·경로 이상을 여러 종류 함께 걸 수 있다(같은 종류 재주입 = 그 주입만 시작 시각 새로). 값 이상이 겹치면 주입 순서대로 차례로 걸리고, 같은 센서를 건드리면 앞 이상이 만든 값 위에 뒤 이상이 걸린다 |
| `POST /demo/clear` `{equipment_id?, kind?}` | `kind` 있으면 그 주입 하나만(장비를 같이 주면 그 장비의 것만), 장비만 있으면 그 장비 전부, 둘 다 없으면 전체. 응답에 `cleared`(해제 건수). 문자열이 아니거나 모르는 장비는 400 |

| kind | 시제품 E 대응 | 바뀌는 것 |
|---|---|---|
| `A05` | `sliding` | **첫 영향 웨이퍼 1매**의 DEP: HF_VRMS −5 V(12.5σ)·HF_LOAD −1 %·RF_REF_POWER +1.5 W — Wafer Sliding 단발 |
| `A06` | `oes` | SPOES_N367 × (1 − 0.01·c·(n+1)), 최저 0.55 — OES 창 오염(센서 이상). 창에 막이 쌓이듯 **매마다 −1σ**(−1 %)씩 누적 |
| `A07` | `mfc` | NH3_FLOW × (1 + 0.00375·c·(n+1)) — MFC 이상. 첫 매 작은 계단(+1σ) 뒤 **매마다 +1σ**(+0.375 %)씩 누적 |
| `A08` | `temp_ctrl` | HTR_PV +0.12·c·(n+1) ℃, HTR_OUT −0.3·c·(n+1) % — 온도 제어 이상. **매마다 +0.8σ·−1σ**씩 누적 드리프트 |
| `path:PC` | `eqp` | 장비 PC 구간: trace·`equipment_alive` 수신 없음(`linktest`·`collector_alive`는 계속) |
| `path:LINK` | `link` | 통신 구간: trace·`equipment_alive`·`linktest` 수신 없음(`collector_alive`는 계속) |
| `path:COL` | `col` | 수집기: **같은 수집기의 장비 전부**(COL-01 = 1~4호기, COL-02 = 5~8호기) 수신 없음 |
| `path:delay` | `delay` | 통신 구간을 지나는 레코드(trace·equipment_alive·linktest, 수집기 자기 신호 제외)를 정상보다 `delay_lag_s`(live.yaml 15초)만큼 일정하게 늦게 수신 — 도착 간격은 그대로라 '끊김' 아님. 설정값은 0 초과·25(= 5 × 장비 PC 기대 5초) 미만, 밖이면 시작 때 오류. `event_ts` 그대로·손실 없음, 해제하면 아직 안 온 늦은 레코드를 즉시 내보냄 |

n = 첫 영향 웨이퍼부터 센 매수(첫 매 = 0), c = `drift_rate_scale`(live.yaml, 기본 1). 값 이상은 주입 때 진행 중인 웨이퍼가
**아직 DEP 전이면 그 웨이퍼부터**(주입 시각 이후 표본만), 아니면 다음 웨이퍼부터 걸린다 → 첫 영향 웨이퍼의 DEP는 주입 뒤 15초 안에 시작한다.
첫 영향 웨이퍼는 `/demo/state` `injected[].first_wafer_id`.

**이상은 서서히 진행한다(W1-P3-06 R, 2026-11-28)**: 현장 FDC에서 드리프트성 이상은 한 매에 튀지 않는다 — 잘 돌던 설비가 몇 매에 걸쳐
벗어나고, 그래서 판정에 EWMA·연속 규칙이 있다. 그래서 드리프트 3종(A06·A07·A08)은 대표 센서(SPOES_N367·NH3_FLOW·HTR_PV)가
**웨이퍼마다 1σ 이하**씩 누적으로 벗어나게 계수를 잡았다(위 표). fmc-data 판정 규칙(5σ 단발·같은 계통 4σ 2개·EWMA)으로 재면
**주입 뒤 4~6매째**에 첫 알람이 난다(장비 8대 실측, `tests/test_fmc_live_onset.py`). 화면 추세에는 정상 구간 → 띠를 벗어나는 과정이 보인다.
`A05`(Wafer Sliding)만 단발 그대로다 — 그 웨이퍼 한 장에서만 일어나는 사건이라 물리적으로 맞고, 5σ 단발 규칙이 잡는 전형이다.

그 전(2026-11-27 W1-P3-06 M)에는 첫 매를 6σ로 끌어올려(`demo_first_wafer_sigma`·진행 시작점 h·표본 바닥) 주입 즉시 알람이 났다.
15초 안에 화면에 보이게 하려던 시연 장치였지만 정상 → 이상이 한 매에 튀어 모니터링 그림이 되지 않아 들어냈다(설정 키도 없앴다).
빠른 시연이 필요하면 `drift_rate_scale`을 올린다(2 = 두 배 빨리 = 2~3매째 알람, 0 이하는 시작 때 오류).
추가 종류 `chamber`(막 누적 가속, 매마다 Vrms +1.25σ)·`heater_aging`·`leak`·`rf_match`는 시제품 E 계수 그대로다(설계 목록 밖).

값 모델(시제품 E `model.js`와 같음 — [`config/live.yaml`](config/live.yaml)): 센서 11개, 장비 기준선 = 평균 + 0.7σ·N(0,1)(EQP-05 HTR_OUT +4.5σ),
기대값 = 기준선 + 기울기 × 세정 후 매수, 값 = 기대값 + 웨이퍼 잡음 σ + 표본 잡음 0.3σ. 레시피 RCP-SIN-A(STABILIZE 2 s·DEP 8 s·PURGE 1 s·PUMP 1 s) + 반송 3 s.
센서마다 수집 주기가 다르다: RF 4개·압력 1 Hz, APC·OES·가스 0.5 Hz, 히터 0.2 Hz → 웨이퍼 1매 98행. 기본 전처리(Step 시작 뒤 3초 제외)를 거치면 DEP 값만 남는다.

### 스풀 — 끊겨도 데이터를 잃지 않게 (W1-P3-06 I, 2026-11-27 추가)

실제 SECS/GEM 설비는 통신이 끊긴 동안 호스트로 갈 메시지를 큐에 쌓았다가(GEM spooling), 다시 붙으면 호스트가 `S6F23`으로
보내기/버리기를 지시한다. 생존 확인(Stream 1)은 쌓지 않는다. 최대 개수·꽉 찼을 때 버릴지 덮어쓸지는 설비 설정이다
(근거: [학습노트 §7](../../../../../../산출물/최종/FMC/FMC_SECSGEM_학습노트.md), PDF Solutions "GEM Message Spooling Capabilities", 미쓰비시 MELSEC iQ-R GEM 매뉴얼 p.202).

| 항목 | fmc-live 동작 |
|---|---|
| 쌓는 때 | `path:PC`·`path:LINK`·`path:COL`이 그 장비 trace 경로를 막는 동안(COL은 같은 수집기 장비 전부) |
| 쌓는 것 | trace만. heartbeat(`equipment_alive`·`linktest`·`collector_alive`)는 예전처럼 버린다 → 끊김 판정은 그대로 |
| 다시 보냄 | 해제 직후(직전 주기 시각부터) 원래 발생 순서로 `flush_rate_per_s`(기본 1000건/초). `event_ts` 그대로, `sent_ts`·`received_ts`는 다시 보낸 시각 → 늦게 온 데이터 |
| 일련번호 | 수집기가 받을 때 매기므로 빈 번호 없음(`collector_seq` 연속) |
| 표시 | 다시 보낸 레코드에만 `spooled: true`, `spool_delay_s`(= 새 수신 − 끊김 없었으면 받았을 시각, 초). 계약 v0.2 밖 필드 — 계약 검사기는 통과(`additionalProperties: true`), 계약 반영(v0.3)은 남은 일 |
| 넘침 | 장비마다 `max_records`(기본 10,000건 ≈ 25분). `overflow: drop_oldest`(기본, 가장 오래된 것 버림 = OverWriteSpool 1) 또는 `drop_newest`(새 것 버림 = 0). 버린 수는 `/demo/state` `spool_overflow_dropped` |
| 끄기 | `spool: false` 또는 `--no-spool` → 예전처럼 끊김 = 손실 |

단순화: S6F23 요청 없이 복구 즉시 보낸다(호스트가 늘 '보내기'를 고른 것과 같음). 스풀은 메모리에 있어 **fmc-live를 재시작하면 쌓인 것은 사라진다**.

단순화(정본과 다른 점):

- 세정(Clean + Precoat)은 25매(1 Lot)마다 **반송 시간 안에 끝난 것으로** 둔다 — 세정 레시피 trace를 내지 않는다(15초/매 주기를 지키려고). `wafers_since_clean`은 0으로 돌아간다.
- `event` 레코드는 내지 않는다 — Bronze에 event 테이블이 없다(V1__init.sql G-2).
- Bronze 구간 heartbeat는 계약에 hop_kind가 없어 따로 내지 않는다. Bronze 생존 = `ingested_ts`(fmc-tracer와 같은 규칙).
- 재시작하면 수집기 일련번호는 DB의 마지막 번호에서 잇고, `sample_no`·Lot은 새로 시작한다(Lot ID에 Lot 시작 시각을 넣어 겹치지 않음).

## 구조

```
fmc-simulator/
├── contract/schema.yaml        # 계약 v0.2 — trace·heartbeat·event·manifest 정의(v0.1에 추가만)
├── config/sample.yaml          # 샘플 설정: 설비 2대, 센서 8개, Lot 25매, 세정 주기, 이상 8건. 줄마다 [근거]·[근거(필기)]·[가정값]
├── config/live.yaml            # fmc-live 설정: PECVD 8대, 센서 11개(시제품 E 값), 수집 주기, 경로(LINK-0n·COL-01/02)
├── src/fmc_simulator/
│   ├── contract.py             # 스키마 읽기·검사, 필드 목록(필수 = v0.1 그대로, v0.2 선택), 시각·수집 건 ID 형식
│   ├── generate.py             # 정상 실행(챔버 세정 주기 포함) → 이상 적용(값 이상 → outage → delay) → 수신 순 정렬·일련번호
│   ├── writers.py              # JSONL·CSV·manifest.json(파일 sha256·건수)
│   ├── cli.py                  # fmc-sim
│   ├── validate.py             # fmc-validate (변환기 출력도 같은 명령으로 검사)
│   ├── live_engine.py          # fmc-live 엔진(DB 없음): 8대 웨이퍼·heartbeat 생성, 값·경로 이상 주입, 수신 순 일련번호
│   └── live_main.py            # fmc-live 실행기: 벽시계 루프, Bronze 적재·보존 정리, 시연 API(http.server)
├── tests/                      # pytest — 계약·재현성·이상 실재·ID 중복·챔버 세정 주기·이벤트
└── sample/                     # 샘플 출력 1회분(덮어쓰기)
```

다른 서비스가 import하는 것(`TRACE_FIELDS`·`HEARTBEAT_FIELDS`·`make_collect_id`·`ms_to_ts`·`ts_to_ms`·`validate_paths`)은 뜻·모양을 바꾸지 않았다. `TRACE_FIELDS`·`HEARTBEAT_FIELDS`는 **필수 필드 목록**(v0.1 생산자가 내는 필드)이고, v0.2 생산자 필드 전체는 `producer_fields("trace")` 등으로 얻는다.

## 무엇을 만드나

| 항목 | 샘플 설정 값 |
|---|---|
| 설비·경로 | `EQP-03`(챔버 A·B) → `LINK-03` → `COL-01`, `EQP-07`(챔버 A) → `LINK-07` → `COL-01` — [`FMC_수집경로_예시.json`](../../최종/FMC/FMC_수집경로_예시.json)과 같은 ID |
| 계층 | Lot 1개 → Wafer 25매 → Recipe `RCP-SIN-A` → Step 4개(STABILIZE 2 s·DEP 8 s·PURGE 1 s·PUMP 1 s), 웨이퍼 사이 반송 3초(trace 없음, heartbeat 계속) |
| 챔버 세정(v0.2) | (설비, 챔버)마다 `wafers_since_clean`을 세고 **25장**에 닿으면 그 챔버만 `RCP-CLEAN`(NF3_CLEAN 30 s → PRECOAT 10 s)을 돌린 뒤 0. Lot이 바뀌어도 이어진다. 샘플은 시작 상태를 EQP-03 CH-A 20·CH-B 3, EQP-07 CH-A 12로 두어 **EQP-03 CH-A와 EQP-07 CH-A가 한 번씩** 세정되고 CH-B는 계속 쌓인다 |
| 드리프트 | HF Vrms(DEP) = 250 V + 0.33 V × `wafers_since_clean` — v0.1은 Lot 안 자리 번호를 곱해 Lot마다 리셋되고 두 챔버가 같은 값을 썼다(버그, v0.2에서 고침) |
| 센서(1 Hz) | 1001 HF_VRMS V · 1003 CHAMBER_PRESSURE Torr(DEP 2.7) · 1004 HTR_PV degC(350) · 1006 RF_REF_POWER W · **1010 HTR_OUT %(+0.40/매) · 1011 APC_POS %(+0.11/매) · 1012 HF_LOAD %(+0.11/매) · 1013 HF_TUNE %(−0.066/매)** · 9701 SPOES_N367 count · 9703 SPOES_F703 count · 2001 NH3_FLOW sccm(80) · 2002 SIH4_FLOW sccm · 2003 NF3_FLOW sccm(세정 때만). 2026-11-26 개정: 9701을 강의 표대로 N 367 nm로 바로잡고 F 703은 9703으로 분리, 조작값 센서 4개 추가(기울기는 강의 층당 값) |
| 수집 계획 | 레시피마다 `trace_id`(SECS TRID)와 SVID 목록: 증착 TRID 1 = NF3 유량·F 703 뺀 11개, 세정 TRID 2 = 13개 전부. `sample_no`(SMPLN)는 (설비, 챔버, TRID)마다 1씩 → 빈 번호 = 빠진 표본 |
| SP-OES | 9701 N 367 nm(Process): 증착 중 80 count, 그 밖 20. 9703 F 703 nm(Clean): 세정 때만 수집, NF3 세정 중 600 → 3,000으로 오르다 단계 시간의 **20%**에서 평탄(종말점) |
| 이벤트(v0.2) | `events.jsonl`: LOT_START·END, WAFER_START·END, CLEAN_START·END, PRECOAT_START·END(+ CEID 가정값). 설비 → 통신 → 수집기를 지나 끊김·지연이 똑같이 걸린다 |
| heartbeat | `equipment_alive` 5 s · `linktest` 10 s · `collector_alive` 5 s (설비마다) |
| 시계 | 설비 시계 어긋남 +2.0 s(EQP-03)·−1.5 s(EQP-07) — 판정은 수신 시각으로 해야 하는 이유 |
| 이상(=진단 정답) | 경로(path): A01 수집기 끊김 · A02 통신 끊김 · A03 설비 끊김(각 60초) · A04 통신 지연 15초 / 공정(process): A05 히터 드리프트 +0.05 ℃/s · A06 웨이퍼 한 장 HF Vrms −5 V(step_shift) · A08 NH3 유량 +0.1 %/s(mfc_drift) / 센서(sensor): A07 SP-OES 이득 감소 exp(−0.003·t)(gain_decay) |
| 출력 | `trace.jsonl` 3,832행 · `heartbeat.jsonl` 356행 · `events.jsonl` 88행 · `manifest.json` (합계 약 3.0 MB, 시뮬레이션 6분 55초) |

값마다 근거는 [`config/sample.yaml`](config/sample.yaml) 주석과 계약 문서 §7. 같은 시드면 출력 파일이 바이트까지 같다(manifest에 생성 시각을 넣지 않음). 난수는 설비·용도별 흐름(값·지연·이벤트·heartbeat)으로 나눠, 이상을 넣어도 정상 부분의 값·시각은 기준 실행과 같다 — 테스트가 이 성질로 "manifest의 이상이 데이터에 실제로 있는지"를 확인한다.

샘플 크기: v0.2는 센서가 5 → 8개, 행마다 선택 필드 5개(약 100바이트)가 늘어 그대로 두면 약 4 MB가 된다. 그래서 ① 레시피별 수집 계획으로 증착 중 NF3 유량을 빼고 ② 웨이퍼 레시피를 15 → 12초로 줄이고(가정값) ③ 세정을 설비마다 1번만 두었다. 두 설비가 **같은 시각에 끝나게** 맞췄다(각 25장 + 세정 1번) — 한 설비만 먼저 끝나면 `fmc-tracer`가 그 설비의 trace 침묵을 Bronze 단계 지연으로 잡는다.

`chamber_cycle`이 없는 설정(v0.1 설정, 예: `fmc-tracer/scenarios/*.yaml`)은 세정 없이 v0.1처럼 돈다. 레시피에 `svids`가 없으면 센서 전부, `trace_id`가 없으면 null.

## 테스트 (2026-11-25 실행)

```text
$ uv run pytest -v
tests/test_fmc_contract_schema.py     12 passed  — 스키마 통과·필수 목록 v0.1 그대로·생산자 필드 정확·v0.1 레코드 통과·게이트 차단·소비자 관용
tests/test_fmc_sim_anomalies.py       11 passed  — 끊김 창 데이터 0·구간 구분·판정 규칙(×5·×2)·지연·드리프트·step_shift·gain_decay·mfc_drift
tests/test_fmc_sim_chamber_cycle.py   11 passed  — 드리프트 = 세정 뒤 매수·챔버마다·세정에서만 리셋·Lot 넘어 이어짐·세정 없는 설정·종말점 20%·이벤트 ↔ trace·SMPLN
tests/test_fmc_sim_determinism.py      3 passed  — 같은 시드 = 같은 sha256, 다른 시드 = 다른 값
tests/test_fmc_sim_ids.py              5 passed  — 수집 건 ID 중복 0, 일련번호 1부터 빈칸 없이 수신 순(trace·heartbeat·event 한 줄)
============================== 42 passed in 4.46s ==============================

$ uv run fmc-sim --config config/sample.yaml --out sample
trace 3832행 · heartbeat 356행 · event 88행 · 이상 8건 → sample/manifest.json
$ uv run fmc-validate sample
계약 v0.2 검사 통과: 4277건, collect_id 중복 0 (레코드 버전: v0.2 4276건)
```

생성기를 일부러 망가뜨려(세정 리셋 안 함·드리프트 0·step_shift 미적용·gain_decay를 빼기로·mfc_drift를 가스 없을 때도·세정 끝 이벤트 1초 이르게·표본 번호 건너뜀) 해당 테스트가 실패하는 것도 확인했다. 결과 표는 계약 문서 §8.

테스트를 서비스 안에 둔 이유: 이 서비스는 독립 uv 프로젝트(고정 의존성)라 그 환경에서 돌린다(`산출물/services/README.md`의 루트 `tests/` 권장과 다름 — 계약 문서 §10 O-7).

## 실데이터가 오면

이 폴더는 그대로 두고 `산출물/services/fmc-converter-<원천이름>/`에 변환기를 만든다. 출력은 같은 계약, 검사는 같은 `fmc-validate`. 대조할 필드 표는 계약 문서 §9. 원천에 수신 시각이 없어 발생 시각을 복사했으면 `received_ts_basis: "copied"`로 표시한다.
