# fmc-tracer — FMC 트레이서 불릿

> **복사본(W1-P4-01, J-6)**: 원본 `산출물/services/fmc-tracer/`(저장소 커밋 a5298f1 시점의 작업 트리, 2026-11-27 복사)을 그대로 옮겼다. 원본은 고치지 않는다.
> 뺀 것: `out/`(실행 결과)·`.omc/`. 더한 것: `Dockerfile`·`.dockerignore`·`src/fmc_tracer/load_job.py`(k3d 적재 Job 진입점 — 지우지 않고 같은 입력 2회 재생). k3d 실행은 `app/platform/k8s/base/jobs/fmc-load.yaml`.


설비 1대·경로 1개 기준으로 FMC의 처음부터 끝까지를 한 줄로 연결한다. 각 단계는 최소 기능만 둔다.

```
시뮬레이터 출력(계약 v0.1) → PostgreSQL Bronze 적재(멱등) → 구간별 heartbeat 판정 → 끊긴 구간 진단 → 알림 → 수집 경로 지도(D안 시제품)
```

- 입력: [`fmc-simulator`](../fmc-simulator/README.md) 출력 폴더(`trace.jsonl`·`heartbeat.jsonl`·`manifest.json`)만 쓴다. 시뮬레이터 코드는 import하지 않는다. 실데이터가 오면 계약 v0.1 형식으로 바꾸는 변환기만 앞에 끼우면 된다.
- 정답: `manifest.json`의 `anomalies`(주입한 이상)와 진단 결과를 비교해 점수를 매긴다.
- 모든 데이터는 가상 데이터다(`is_simulated: true`). 실제 장비·회사 정보는 들어 있지 않다.

## 실행

Python 3.12, uv 0.13.8, psycopg 3.3.9, pytest 9.2.0. 버전은 `pyproject.toml`·`uv.lock`에 고정했다.

PostgreSQL은 로컬 Docker 컨테이너 하나를 쓴다. 시험용이라 비밀번호 없이 127.0.0.1에만 연다.

```bash
docker run -d --name fmc-tracer-pg -p 127.0.0.1:55432:5432 \
  -e POSTGRES_USER=fmc -e POSTGRES_DB=fmc -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18.7
```

접속 정보는 환경변수 `FMC_PG_DSN`으로 바꿀 수 있다(기본값 `postgresql://fmc@127.0.0.1:55432/fmc`).

```bash
cd 산출물/services/fmc-tracer
uv sync
uv run fmc-tracer --sim-out ../fmc-simulator/sample --reload-twice          # 끝까지 재생 + 평가(전부 맞고 오탐 0이면 종료 코드 0)
uv run pytest -v                                                            # 13개(PG 없으면 통합 5개는 건너뜀)
```

수집 경로 지도와 함께 시연하려면 다음 순서로 실행한다.

```bash
uv run fmc-tracer --sim-out ../fmc-simulator/sample --map-meta out/map_meta.json      # ① 시뮬레이터 구성으로 지도 입력 만들기
(cd ../../최종/FMC/시제품_D_수집경로지도 && npm run build -- ../../../services/fmc-tracer/out/map_meta.json)   # ② 지도 빌드
(cd ../../최종/FMC/시제품_D_수집경로지도 && npm run serve)                              # ③ http://127.0.0.1:8771
uv run fmc-tracer --sim-out ../fmc-simulator/sample --run-id demo \
  --status ../../최종/FMC/시제품_D_수집경로지도/viewer/status.json --speed 2          # ④ 2배속 재생 — 지도가 5초마다 따라온다
```

시연이 끝나면 지도 폴더에서 `npm run build`(인자 없이)를 실행해 원래 예시 화면으로 되돌린다.

## 한 주기(5초, 시뮬레이션 시각)에 하는 일

1. **적재**: 수신 시각이 지금까지인 레코드를 Bronze에 넣는다. 테이블은 `bronze.trace`와 `bronze.heartbeat`이고, 원 레코드는 JSONB로 통째 보존한다. 키는 `(run_id, collect_id)`이고 `ON CONFLICT DO NOTHING`으로 같은 건을 다시 넣어도 무시한다.
2. **판정**: 구간별 마지막 수신 시각을 DB에서 다시 읽는다. 경과가 기대 주기의 2배를 넘으면 `delayed`, 5배를 넘으면 `down`(끊김 의심)이다. 시각은 수신 쪽 시계 기준이다. 정상으로 돌아갈 때는 연속 2번 정상이어야 한다(되튐 방지).
3. **진단**: 신호가 흐르는 방향으로 끊긴 구간 하나를 짚는다(`judge.py` 모듈 설명).
4. **알림**: 진단이 바뀔 때만 `ops.alert`에 남기고 화면에 출력한다. "확인 중(pending)"일 때는 알림을 미룬다.
5. **지도**: `status.json`을 원자적으로 바꿔 쓴다(임시 파일에 쓴 뒤 교체). 진단 결과는 `diagnosis[]`로 함께 넘긴다.

## 결과(2026-11-23 실행)

| 입력 | 정답 | 감지 지연(초) | 오탐 주기 | 알림 | Bronze 적재 / 중복 무시 |
|---|---|---|---|---|---|
| `sample`(설정 그대로, `--reload-twice`) | 4/4 | 10 · 25 · 25 · 45 | 0 | 11 | 3,390 / 3,390 |
| `scenarios/v1_shift` — 이상 시각을 5초 배수에서 비켜 놓음, 지연 25초 | 4/4 | 17 · 27 · 28 · 54 | 0 | 11 | 3,437 / 0 |
| `scenarios/v2_swap` — 설비를 바꿔 이상을 주입 | 4/4 | 10 · 25 · 28 · 54 | 0 | 11 | 3,508 / 0 |
| `scenarios/v3_link30` — linktest 30초(secsgem 기본값) | 3/3 | 25 · 25 · 25 | 0 | 10 | 3,211 / 0 |
| 이상 없음(`--no-anomalies`) | — | — | 0 | 0 | 4,200 / 0 |

A05(값 drift)는 수집 경로 문제가 아니라 FDC 값 판정 문제라서 이 트레이서의 범위 밖이다.

## 트레이서로 찾은 결함과 수정

첫 실행 결과는 정답 1/4, 오탐 22주기(10.8%), 알림 18건이었다. 결함 다섯 개를 찾아 고쳤다.

| # | 증상 | 원인 | 수정 |
|---|---|---|---|
| 1 | 통신이 끊겼는데 "설비 끊김"으로 짚음 | 경로 앞에서부터 처음 이상인 구간을 골랐다(메타데이터 문서·지도 `firstBad`도 같은 규칙) | 신호 방향 규칙으로 바꿨다. 수집기까지는 조용한 구간 중 가장 수집기 쪽, 수집기 뒤는 가장 앞 단계를 짚는다 |
| 2 | 통신 끊김을 "설비 지연"으로 먼저 알림 | 설비 신호 주기(5초)가 통신 linktest 주기(10초)보다 짧아 설비가 먼저 늦어 보인다 | 관측점 쪽 구간이 자기 주기를 넘겨 조용하면 그 구간을 짚는다. 판단할 수 없으면 "확인 중"으로 두고 알림을 미룬다 |
| 3 | 수집기 복구 직후 "통신 끊김"으로 오진 | 수집기가 꺼진 동안 앞 구간은 관측할 수 없었는데도 그 시간을 끊김으로 셌다. 되튐 방지 때문에 상태도 늦게 풀렸다 | 수집기가 다시 살아난 시각부터 경과를 센다. 앞 구간과 수집기 뒤 단계의 되튐 이력도 지운다 |
| 4 | 시뮬레이션이 끝난 뒤 수집기를 끊김으로 오탐 | 입력이 끝난 시간까지 판정했다 | 판정은 시뮬레이션 끝까지만 한다. 늦게 도착한 레코드의 적재는 계속한다 |
| 5 | 다른 `--run-id`로 재생하면 결과가 비어 있음 | 기본 키가 `collect_id` 하나라서 다른 실행의 같은 건을 전부 중복으로 무시했다 | 기본 키를 `(run_id, collect_id)`로 바꿨다 |

평가 쪽도 한 군데 고쳤다. 한 이상의 여유 창(종료 후 60초)이 다음 이상의 창과 겹치면 다음 이상을 맞게 짚은 것이 앞 이상의 오진으로 집계됐다. 이 경우는 오진에서 빼도록 바꿨다. 판정 로직이 아니라 채점 방식만 바꾼 것이다.

결함 2는 `sample`에 맞춰 처음 고친 방식이 이상 시각을 비켜 놓은 `v1_shift`에서 다시 틀렸다. 그래서 기준을 바꿨다. 같은 샘플로만 맞추면 과적합이 생기므로 변형 시나리오를 테스트(`tests/test_replay_pg.py`)에 넣어 고정했다.

## 한계

- **지연(delay)은 시작할 때만 잡힌다.** 도착 간격만으로 판정하므로 일정하게 15초 늦게 오는 상태가 이어지면 간격이 다시 정상이 되어 "정상으로 돌아옴"으로 나온다(`sample` A04: 03:30 지연 → 03:45 정상, 실제 지연은 04:20까지 계속). 지연이 계속되는지 보려면 수신 시각에서 발생 시각을 뺀 latency를 봐야 한다. 그런데 설비 시계가 어긋나 있다(시뮬레이터 ±2초). 그래서 기준선을 재서 보정해야 한다. 다음 단계에서 한다.
- 판정 배수(×2·×5), 되튐 방지(2번), 관측점 쪽 판단 배수(×1.5)는 가정값이다. 실제 설비·구간별 허용 지연을 받으면 `Rules` 값만 바꾼다.
- 로컬 Docker PostgreSQL에서만 돌렸다. k3d·Azure에는 아직 올리지 않았다.
- 경로는 `설비 → 통신 → 수집기 → Bronze`까지다. Silver·Gold는 아직 없다.

## 구조

```
fmc-tracer/
├── src/fmc_tracer/
│   ├── judge.py      # 판정·진단 순수 함수(DB·시계 없음)
│   ├── db.py         # Bronze 적재(멱등)·마지막 수신 시각·알림 기록
│   ├── replay.py     # 시간 순 재생 루프, status.json, 지도 메타데이터
│   ├── evaluate.py   # manifest 정답과 비교(맞음/부분/놓침, 감지 지연, 오탐)
│   └── cli.py        # fmc-tracer
├── scenarios/        # 과적합 확인용 시뮬레이터 설정 변형 3개
├── tests/            # test_judge.py(순수 8개) · test_replay_pg.py(PG 통합 5개)
└── out/              # 실행 결과(커밋하지 않음)
```
