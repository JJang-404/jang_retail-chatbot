# W1-P3-06 A 검증 기록 — 실시간 데이터 생성기 fmc-live

| 항목 | 내용 |
|---|---|
| 문서 ID | FMC-W1-P3-06-A-검증 |
| 주차·단계 | 1주차 · P4 개발(W1-P3-06 재설계의 구현 분담 A) |
| 작성일 | 2026-11-27 (RUN_TS 2611272155 — 실연동 시작 21:55 KST) |
| 입력(근거) | 설계 [`P3_설계/W1-P3-06_모니터링재설계.md`](../P3_설계/W1-P3-06_모니터링재설계.md) §2·§3-2·§7 A, 계약 v0.2 [`contract/schema.yaml`](../app/services/fmc-simulator/contract/schema.yaml), 적재 규칙 [`fmc-tracer/src/fmc_tracer/db.py`](../app/services/fmc-tracer/src/fmc_tracer/db.py)·[`V1__init.sql`](../app/platform/data/postgres/V1__init.sql), 값 모델 시제품 E `산출물/최종/FMC/시제품_E_모니터링/viewer/model.js`(SENSORS·makeTrueBase·FAULTS·PATH_FAULTS)·`만든방법.md` §1~§3 |
| 상태 | 검증 |

## 과제 요구 → 위치 (J-3)

| [요청] | 위치 | 결과 |
|---|---|---|
| 장기 실행 프로세스 `fmc-live`(시뮬레이터 패키지 새 콘솔 명령, Python 3.12/uv, 버전 고정) | [`pyproject.toml`](../app/services/fmc-simulator/pyproject.toml) `fmc-live = "fmc_simulator.live_main:main"`, 새 의존성 `psycopg[binary]==3.3.9`(uv.lock), HTTP는 표준 라이브러리 — [`app/VERSIONS.md`](../app/VERSIONS.md) "fmc-simulator · fmc-live" 절 | PASS |
| EQP-01~08 PECVD, 챔버·센서 11개·Lot 25매·RCP-SIN-A Step, 장비마다 15초/매(엇갈림) | 설정 [`config/live.yaml`](../app/services/fmc-simulator/config/live.yaml), 엔진 [`live_engine.py`](../app/services/fmc-simulator/src/fmc_simulator/live_engine.py) | PASS(단위·실연동) |
| 계약 v0.2 trace(Step 안 표본, 센서별 수집 주기)·구간별 heartbeat(EQP PC·LINK-0n·COL-01/02, Bronze) → `bronze.trace`·`bronze.heartbeat`, `run_id=live`, `is_simulated=true`, DSN `FMC_PG_DSN` | 실행기 [`live_main.py`](../app/services/fmc-simulator/src/fmc_simulator/live_main.py) `BronzeWriter`(fmc-tracer db.load와 같은 INSERT … ON CONFLICT DO NOTHING) | PASS. Bronze 구간은 계약에 hop_kind가 없어 `ingested_ts`로 대신(§4) |
| 기본 = 전부 정상, 끝없이 | 주입 없으면 이상 없음 — 단위 §2-1 | PASS |
| 시연 API 8090: `GET /demo/state`·`POST /demo/inject`·`POST /demo/clear`, `/healthz` | `live_main.make_handler`(`/api/demo/…`도 받음) | PASS(단위·실연동) |
| A05 Sliding·A06 OES 창 오염·A07 MFC·A08 온도(시제품 E와 같은 신호), `path:LINK`·`path:PC`·`path:COL`·`path:delay`(+15초) | `live_engine.VALUE_FAULTS`·`PATH_FAULTS`, 대응표는 [README §fmc-live](../app/services/fmc-simulator/README.md) | PASS |
| `--backfill-wafers N`, 보존 상한(오래된 `live` 행 삭제) | `--backfill-wafers`, `--retention-min`(기본 60분, §4) | PASS(실연동 60매 백필·15분 보존 정리) |
| 단위 테스트(DB 없음): 정상 ±3σ ≥ 99%, 주입이 맞는 센서·구간만 바꿈, 해제 복원, 계약 검사 | [`tests/test_fmc_live.py`](../app/services/fmc-simulator/tests/test_fmc_live.py) 25개 | PASS 25/25(전체 73/73) |
| 실연동: 클러스터 PG, 백필 60, 약 2분, 장비별 행 수, 경로 이상 1·값 이상 1 주입 확인, 해제, 종료 | §3 | PASS |
| 실행 명령 문서화(dev-up.sh 반영은 통합 담당) | README §fmc-live, 아래 §1 | 문서만(스크립트는 고치지 않음) |

## 1. 실행한 명령

```bash
cd jang_retail-chatbot/실습산출물/1주차/app/services/fmc-simulator
uv lock && uv sync                                   # psycopg[binary]==3.3.9 추가(psycopg·psycopg-binary·tzdata(win32 표식) 3개만 늘어남)
uv run --frozen pytest -q                            # 73 passed (fmc-live 25 + 기존 48)
# 변이 시험: 아래 3가지를 일부러 망가뜨려 해당 테스트가 실패하는지 확인 후 원복
#   linktest가 LINK를 안 지나게 / A07이 2002(SiH4)를 바꾸게 / 세정 리셋 끔

# 실연동 — 이미 15432를 다른 프로세스가 쓰고 있어 같은 서비스를 15442로 따로 port-forward(검증 뒤 종료)
kubectl port-forward -n fmc-store svc/postgresql 15442:5432 &
export PGPASSWORD="$(kubectl get secret -n fmc-app fmc-app-secrets -o 'jsonpath={.data.POSTGRES_PASSWORD}' | base64 -d)"   # 출력 안 함(R-3)
export FMC_PG_DSN="postgresql://postgres@127.0.0.1:15442/fmc"
uv run --frozen fmc-live --backfill-wafers 60 --duration-s 300 &      # 21:55:06 시작
curl -X POST 127.0.0.1:8090/demo/inject -d '{"equipment_id":"EQP-03","kind":"path:LINK"}'
curl -X POST 127.0.0.1:8090/api/demo/inject -d '{"equipment_id":"EQP-06","kind":"A07"}'   # 21:55:31
#   (80초 뒤 DB 조회 — §3-2)
curl -X POST 127.0.0.1:8090/demo/clear -d '{}'                                                # 21:59:06
#   (35초 뒤 DB 조회 — §3-3) → 300초에 스스로 종료
uv run --frozen fmc-live --backfill-wafers 60 --retention-min 15 --duration-s 70              # 재시작·보존 정리(§3-4)
kill <port-forward PID>
```

**통합용 실행 명령**(dev-up.sh에 넣을 것 — 이 문서는 스크립트를 고치지 않음): dev-up.sh의 `FMC_PG_DSN`(비밀번호 포함, 15432) 그대로

```bash
(cd "$SV/fmc-simulator" && start fmc-live fmc-live.log uv run --frozen fmc-live --backfill-wafers 60 --host 127.0.0.1 --port 8090)
wait_http fmc-live http://127.0.0.1:8090/healthz 30
```

환경 변수: `FMC_PG_DSN`(필수) · `PGPASSWORD`(DSN에 없으면) · 선택 `FMC_LIVE_PORT`(8090)·`FMC_LIVE_HOST`(127.0.0.1)·`FMC_LIVE_BACKFILL`(0)·`FMC_LIVE_RETENTION_MIN`(60)·`FMC_LIVE_RUN_ID`(live)·`FMC_LIVE_CONFIG`.

## 2. 결과 표

### 2-1. 단위 테스트 (DB 없음, `tests/test_fmc_live.py`)

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| 정상 표본 ±3σ | 기준선 + 기울기 × 세정 후 매수 ±3σ 안 ≥ 99% | **99.63%**(67,738/67,992, 8대 × 120매) | `test_normal_samples_within_3sigma` |
| 정상 웨이퍼 요약(DEP 평균) ±3σ | ≥ 99% | **99.73%**(10,521/10,549) | `test_normal_wafer_dep_mean_within_3sigma` |
| 8대 × 15초/매, 웨이퍼 98행, 센서 11개·주기(1 Hz 12·0.5 Hz 7·0.2 Hz 5 표본) | 표대로 | PASS | `test_eight_equipment…`·`test_eleven_sensors…` |
| 세정 주기 | 세정 후 매수 0→24→0 | PASS | `test_clean_cycle_resets_since` |
| heartbeat 3종 × 8대(EQP·LINK-0n·COL-01/02) | 30분에 5초·10초·5초 주기만큼 | PASS | `test_heartbeats_all_hops` |
| 계약 v0.2 | `record_errors` 0건, 필드 = `producer_fields` 순서, `is_simulated=true` | PASS | `test_records_validate_against_contract` |
| 수집 건 ID·일련번호 | 중복 0, 장비마다 1부터 빈칸 없음, 재시작 때 이어 매김 | PASS | `test_collect_id…`·`test_resume_seq_continues` |
| 값 이상 A05~A08 | 그 장비의 그 센서만, 그 방향으로(A05 Vrms·Load↓ 반사파↑, A06 N367↓, A07 NH3↑, A08 HTR_PV↑·HTR_OUT↓) | PASS 4/4 | `test_value_injection_changes_right_sensor[*]` |
| A05 = 단발 | 웨이퍼 1매·DEP만, Vrms −5 V | PASS | `test_a05_sliding_is_single_wafer` |
| 램프 | A07 편차가 매마다 커짐 | PASS | `test_value_ramp_grows` |
| 경로 끊김 | PC: trace·equipment_alive 없음(linktest·collector_alive 계속) / LINK: + linktest 없음 / COL: COL-01 장비 4대 전부 없음, COL-02 장비 정상 | PASS 3/3 | `test_path_down_stops_right_hops[*]` |
| 경로 지연 | 통신 구간 레코드 수신 ≥ +15초, collector_alive 안 늦음, 손실 0 | PASS | `test_path_delay_adds_15s_without_loss` |
| 해제 | 값 = 기준 실행과 같음, 끊긴 구간 다시 수신, 한 장비만 해제 가능 | PASS 3/3 | `test_clear_*` |
| HTTP | `/healthz`·`/demo/state`·`/demo/inject`·`/api/demo/inject`·`/demo/clear` 200, 모르는 장비·종류 400, 없는 경로 404 | PASS | `test_http_api`, `test_inject_rejects_unknown` |
| 전체 회귀 | 기존 시뮬레이터 테스트 그대로 통과 | **73 passed**(14.98 s) | `uv run --frozen pytest -q` |

### 2-2. 실연동 (k3d `fmc-store/postgresql`, run_id=`live`)

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| 기동·백필 60매 | 장비마다 15분 정상 이력 | 백필 trace 46,782 · heartbeat 3,601행을 2초에 적재, `/healthz` status ok | §3-1 로그 |
| 장비별 행 수(시작 1분 46초 뒤) | 8대 모두 들어옴 | 표 §3-1(장비당 trace 약 6,500행·웨이퍼 67~68매·heartbeat 약 503행) | §3-1 |
| 경로 이상 `path:LINK` EQP-03 | 주입 뒤 trace·equipment_alive·linktest 0, collector_alive 계속 | 주입 뒤 80초: trace 0행, EQP-03·LINK-03 heartbeat 0행(나이 82.3초), COL-01 collector_alive 16행(나이 2.4초) | §3-2 |
| 값 이상 `A07` EQP-06 | 다음 웨이퍼부터 NH3 상승 | 주입 전 80.75 → 주입 뒤 80.10·81.50·83.07·83.42·84.89·85.65 sccm(매마다 상승), 같은 시각 EQP-05 79.3~80.5 | §3-2 |
| 해제 | 끊긴 구간 다시 수신, 값 정상 | 해제 35초 뒤 EQP-03 trace 218행·heartbeat 3종 다시 수신(나이 ≤ 1.5초), EQP-06 NH3 97.33 → 79.78·80.18 | §3-3 |
| 재시작 이어 쓰기 | 일련번호 이어 매김·빈칸 없음, 백필은 빈 구간만 | 마지막 번호부터 이어 감(EQP-01 8,460~9,005 = 546행, EQP-03 6,973~7,500 = 528행, 빈칸 없음), 백필 7초분만 | §3-4 |
| 보존 상한 | 기간 밖 `live` 행만 삭제 | `--retention-min 15`: 17,198행 + 3,393행 삭제, 가장 오래된 수신 12:40 → 12:46, 다른 run_id(e2e-sample·fmc-load 6,056행씩) 그대로 | §3-4 |
| 종료 | 프로세스·port-forward 정리 | fmc-live 2회 모두 스스로 종료, 15442·8090 LISTEN 0 | §1 |

## 3. 실연동 증적(DB 조회 원문 요약)

### 3-1. 장비별 행 수 — 12:56:52 UTC (시작 21:55:06 KST = 12:55:06 UTC, 백필 60매 포함)

| equipment_id | trace_rows | wafers | hb_rows | trace 마지막 수신 나이(초) |
|---|---|---|---|---|
| EQP-01 | 6,577 | 68 | 505 | 0.8 |
| EQP-02 | 6,566 | 67 | 503 | 2.9 |
| EQP-03 | 6,033 | 62 | 479 | **81.0** (`path:LINK` 주입 중) |
| EQP-04 | 6,544 | 67 | 502 | 1.1 |
| EQP-05 | 6,530 | 67 | 502 | 1.3 |
| EQP-06 | 6,514 | 67 | 502 | 1.4 |
| EQP-07 | 6,500 | 67 | 503 | 1.5 |
| EQP-08 | 6,489 | 67 | 503 | 0.7 |

### 3-2. 주입 뒤(12:55:31 주입, 80초 뒤 조회)

| EQP-03 구간 | hb_kind | 마지막 수신 나이(초) | 주입 뒤 행 |
|---|---|---|---|
| COL-01 | collector_alive | 2.4 | 16 |
| EQP-03 | equipment_alive | 82.3 | 0 |
| LINK-03 | linktest | 82.3 | 0 |

EQP-03 trace: 주입 뒤 0행(주입 전 6,024행). EQP-06 NH3_FLOW DEP 평균(최근부터): W07 85.65 · W06 84.89 · W05 83.42 · W04 83.07 · W03 81.50 · W02 80.10(여기까지 주입 뒤) · W01 80.75 · 앞 Lot W25 80.60.

### 3-3. 해제 뒤(12:59:06 해제, 35초 뒤)

EQP-03: collector_alive 7 · equipment_alive 7 · linktest 4행, trace 218행(나이 ≤ 1.5초). EQP-06 NH3: W18 80.18 · W17 79.78(해제 뒤) · W16 97.33 · W15 95.65(해제 전).

### 3-4. 재시작·보존 정리

로그: `이어 쓰기: 기존 행의 마지막 수신 2026-11-27T13:00:08.144Z, 일련번호 {EQP-01: 8459, …}` → `백필 … (7초)` → `보존 기간 15.0분 밖 17198행 삭제` → `3393행 삭제`. 조회 뒤 `bronze.trace` 크기 83 MB(전체 57,905행 → 색인 포함 약 1.4 KB/행).

## 4. 판단·단순화 (설계와 다른 점)

| 항목 | 내용 | 이유 |
|---|---|---|
| 보존 기본값 60분 | 요청 예시는 2시간. 실측 1.4 KB/행 × 약 19만 행/시간 → 2시간 약 550 MB, PG PVC 2 Gi | 노트북 DB를 작게. `--retention-min 120`으로 바꿀 수 있음 |
| Bronze heartbeat | 레코드를 내지 않음 — 계약 hop_kind에 bronze가 없음(추가만 규칙상 이 작업에서 계약을 바꾸지 않음) | Bronze 생존 = `ingested_ts`(fmc-tracer `last_seen`과 같은 규칙). fmc-data(B)가 이 규칙으로 판정 |
| 세정 | 25매마다 반송 시간 안에 끝난 것으로 — 세정 레시피 trace 없음 | 15초/매 주기 유지 |
| event 레코드 | 내지 않음 | Bronze에 event 테이블 없음(V1__init.sql G-2) |
| A05 | 시제품 E `sliding`(주입 뒤 첫 웨이퍼 1매) | 설계 표기 "Sliding·드리프트" 중 Sliding으로 구현. 드리프트(막 누적 가속)는 추가 종류 `chamber`로 받음 |
| path:delay | +15초(시제품 E는 45초) | 설계 §3-2 값 |
| 시간 지연 | 값 이상은 다음 웨이퍼 시작(≤ 15초)부터, 경로 이상은 다음 수신(≤ 1초)부터 | 웨이퍼 단위로 값을 만들기 때문 |

## 5. 하지 않은 것·남은 일

- `app/scripts/dev-up.sh`·`dev-down.sh` 반영 — 통합 담당(§1 명령). `00_산출물목록.md` 행 추가도 통합 담당(이 작업은 지정 파일만 고침).
- 게이트웨이 `/api/demo/**` → 8090 라우트(B 담당)와 화면 시연 줄(D 담당)과의 연결은 확인하지 않았다(fmc-live 쪽은 `/api/demo/…` 접두사도 받음).
- Docker 이미지(`fmc/fmc-simulator:0.1.0`) 다시 빌드·k3d 배포는 하지 않음 — 호스트 실행 전제. 이미지에 넣으려면 psycopg가 lock에 들어 있어 `uv sync --frozen`으로 된다.
- 실연동 뒤 `run_id='live'` 행(약 4.6만 trace)은 DB에 남겨 두었다 — 다음 fmc-live 기동 때 이어 쓰고 보존 기간으로 정리된다. 지우려면 `--reset`.
- 실패·재시도: 단위 테스트 1회 실패(테스트 코드가 heartbeat에서 `svid`를 읽음 → 필터 추가) 1회 수정 후 통과. 실연동은 1회에 통과.
