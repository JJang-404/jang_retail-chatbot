# W2-P4-01 — fmc_ingest DAG 구현 (1차)

| 항목 | 내용 |
|---|---|
| 문서 ID | W2-P4-01 |
| 주차·단계 | 2주차 · P4 개발 |
| 작성일 | 2026-11-28 |
| 입력(근거) | [W2-P3-01_파이프라인설계서.md](../P3_설계/W2-P3-01_파이프라인설계서.md) — 이 문서가 설계한 `fmc_ingest` DAG를 그대로 구현한다 |
| 상태 | 초안 — 설비 줄기는 실제 구현·실행 검증 완료, 문서 줄기는 구조만(§1 범위) |

> 사용자 지시로 1주차 app(services/*)을 2주차/app으로 복사한 뒤(`app/P4_출처.md`), 그 코드를 그대로 호출해 DAG를 만들었다. 새 판정 규칙은 만들지 않았다(ADR-203, ADR-205).

## 1. 구현 범위 — 정직하게 나눈다(R-6)

| 구간 | 상태 | 비고 |
|---|---|---|
| 설비 줄기(`init_run`~`publish_report`, `abort_equipment` 포함) | **실제 구현 + 실행 검증** | fmc-sim·fmc-validate·fmc_tracer.load_job·fmc_data.batch_dag(신규)를 그대로 호출. §2 |
| 문서 줄기(`extract_docs`~`swap_alias`, `extract_graph`·`load_graph` 포함) | **구조만** | Mermaid 그래프·트리거 규칙은 설계서 §4와 똑같이 맞췄다(노드 이름·간선·`one_failed`/`all_done` 전부 일치). 태스크 본문은 `{"implemented": false}`만 돌려주고 바로 성공한다 — ES·Qdrant 색인, LiteLLM 호출, 그래프 DDL 적용은 각각 더 큰 후속 작업(§5) |
| Silver·Gold 테이블 적재 | **안 함** | DDL 자체가 없다(W2-P3-01 §9 #4, 정본 공백) — `load_silver_gold`는 이름만 설계서를 따르고 실제로는 `ops.alert`까지만 쓴다 |

## 2. 설비 줄기 — 무엇을 실제로 호출하나

| 태스크 | 실제로 부르는 것 | 새로 만든 코드 |
|---|---|---|
| `init_run` | 순수 Python — conf+데이터 구간(logical_date) 해시로 `run_id` 결정(멱등 키, `now()` 안 씀, R3) | 없음(DAG 안 함수) |
| `extract_sim` | `services/fmc-simulator` venv의 `fmc-sim`(콘솔 스크립트) | 없음 |
| `validate_contract` | 같은 venv의 `fmc-validate` | 없음 |
| `load_bronze` | `services/fmc-tracer` venv의 `python -m fmc_tracer.load_job`(이미 있던 멱등 적재 — "같은 입력 재생" 자체 검사 포함) | **버그 수정 1건**(§4) |
| `judge_path` | `services/fmc-data` venv의 신규 `fmc_data/batch_dag.py` → `service.FmcData.path_result(run_id, eq, as_of)`(FC-09 `path_engine.judge_path` 호출, W2-P3-01 §2.5 결정대로 fmc-tracer가 아닌 FC-09를 부름) | **신규**: `fmc_data/batch_dag.py` |
| `judge_value` | 같은 신규 모듈 → `value_judge.judgement(equipment_id, rows, baseline_n, run_n, min_samples, recover_k)`("루프 없는 값 판정" — FC-09가 이미 가진 배치용 함수) | 같은 파일 |
| `load_silver_gold` | 같은 신규 모듈의 `load-alerts` — `alerts.transition_rows`·`alerts.value_alert_row`로 전이 행을 만들어 `repo.insert_alerts`로 `ops.alert`에 쓴다(Silver·Gold는 DDL 없어서 안 씀) | 같은 파일 |
| `abort_equipment` | 순수 Python — `validate_contract`·`load_bronze` 중 하나라도 실패하면(`trigger_rule=one_failed`) 쓰기 0건 기록 | 없음 |

### 2.1 신규 파일

| 파일 | 내용 |
|---|---|
| `app/services/fmc-data/fmc_data/batch_dag.py` | DAG 재처리 진입점. `judge-path`·`judge-value`·`load-alerts` 서브커맨드. FC-09의 기존 함수(`service.FmcData.path_result`·`value_judge.judgement`·`repo.insert_alerts`·`alerts.*`)만 부른다 — 새 판정 규칙 0건 |
| `app/airflow/lib/subprocess_utils.py` | DAG 태스크가 각 서비스 venv의 실행 파일을 직접 부르는 공용 함수(`run_uv`) — 이름은 `run_uv`지만 실제로는 uv를 거치지 않고 venv 파이썬/콘솔 스크립트를 직접 실행한다(§4 이유) |
| `app/airflow/dags/fmc_ingest.py` | DAG 본체. TaskFlow API(`airflow.sdk`), 설계서 §4 Mermaid와 노드·간선 1:1 |

## 3. Airflow 실행 환경

| 항목 | 값 |
|---|---|
| 버전 | `apache-airflow==3.2.2`(0주차 `versions.lock.md`가 가리키는 버전과 같음, 이미지 `apache/airflow:3.2.2-python3.12`는 로컬에 받아 있었다) |
| 설치 방식 | **pip/uv 기반 standalone**(`app/airflow/.venv`), Docker 이미지는 안 씀 — 이유는 §4 |
| 의존성 고정 | Airflow 공식 constraints(`constraints-3.2.2/constraints-3.12.txt`)로 설치 — 처음에 constraints 없이 설치했더니 fastapi/pydantic 버전이 안 맞아 `airflow dags test` 자체가 pydantic 내부 오류로 죽었다(§4-1) |
| DB·executor | SQLite + 기본(standalone 모드) — 로컬 검증용, R-2(로컬·비용 0) |
| 실행 방법 | `airflow dags test fmc_ingest <logical_date> --conf '{...}'`(동기 실행 — 스케줄러 없이 그 자리에서 태스크를 돈다) |

## 4. 실행하며 찾은 버그 5건과 수정 (R-6 — 추측하지 않고 실행해서 찾았다)

| # | 증상 | 원인 | 수정 |
|---|---|---|---|
| 1 | `airflow dags test` 자체가 `PydanticUserError`로 죽음 | `uv pip install apache-airflow==3.2.2`를 제약 없이 설치해 fastapi 0.165.0·pydantic 2.14.4(오늘 기준 최신)가 깔렸는데, 3.2.2는 더 오래된 조합을 기대 | Airflow 공식 constraints 파일로 재설치(fastapi 0.136.1·pydantic 2.13.4) |
| 2 | `extract_sim` 실패: `Project directory .../airflow/services/fmc-simulator does not exist` | `subprocess_utils.SERVICES_DIR`를 `parents[1]`로 계산해 `app/airflow/services`를 가리킴(실제는 `app/services`) | `parents[2]`로 수정 |
| 3 | `extract_sim` 실패: `FileNotFoundError: config/sample.yaml` | `--config` 상대 경로가 서브프로세스의 cwd(서비스 폴더가 아님) 기준으로 풀림 | `SIM_CONFIG`를 절대 경로로 변경 |
| 4 | `load_bronze`가 매번 `"result": "FAIL"` | `fmc_tracer/load_job.py`의 자체 중복 검사 SQL이 `run_id`로 좁히지 않아, 공유 DB에 다른 run_id들의 데이터가 섞여 있으면 "다른 run_id의 같은 collect_id"를 중복으로 오판 | `DUP_SQL`에 `WHERE run_id = %s` 추가(이 run_id 범위로 좁힘) — 재확인: 수정 전 `duplicate_collect_id: {trace: 6398, ...}`(오탐) → 수정 후 `{trace: 0, heartbeat: 0}`, `"result": "PASS"`. **메인 세션에 알림 → 1주차 원본도 같은 결함으로 확인돼 고침**(`load_job.py` + `app/scripts/verify-infra.sh:96`, 유일성 제약이 `(run_id, collect_id)`인데 검사는 `collect_id`만 보던 것. fmc-tracer 시험 13개 통과 — 2주차 사본과 같은 수정이라 다음 fmc-tracer 재동기화 때 양쪽이 같아짐) |
| 5 | `judge_path`/`judge_value`가 **Airflow 안에서만** 간헐적으로 `ModuleNotFoundError: No module named 'fmc_data'`(독립 실행 땐 5/5 통과) | `fmc_data`가 그 venv의 site-packages에 editable 설치가 안 돼 있었다 — 그동안 되던 건 `python -m`이 cwd를 `sys.path`에 넣어 **그 프로젝트 폴더 안에서 실행할 때만** 우연히 찾아졌기 때문. Airflow 태스크의 cwd는 서비스 폴더가 아니라서 실패 | `subprocess.run(..., cwd=서비스폴더)`로 명시(§2.1 `subprocess_utils.py`) — `/tmp`에서 재현 → 수정 후 같은 자리에서 재확인해 통과 |
| (부수) | `abort_equipment`·`hold_alias`가 실패해도 절대 실행되지 않음 | 처음 DAG 코드에서 두 태스크가 `init_run`에만 의존해 "하나라도 실패"(`one_failed`)가 반응할 간선 자체가 없었음 | `[validated, loaded] >> aborted`, `[lic, verified] >> held`로 간선만 추가(값은 안 씀) |

버그 5건 모두 **실행해서 발견**했다(설계 검토만으로는 안 보였다) — R-6 "실행하지 않은 것을 실행했다고 쓰지 않는다"의 반대 방향, 실행 전에는 "될 것"이라고 쓰지 않았다.

## 5. 다음(이번 범위 밖)

| 항목 | 내용 |
|---|---|
| 문서 줄기 실제 구현 | ES·Qdrant 색인, LiteLLM 호출(`embed_chunks`), 그래프 추출(`extract_graph`) — 각각 별도 프롬프트(P4-02 이후 제안) |
| 그래프 DDL 적용 | `graph.node`·`graph.edge`(W2-P3-02 §9-2)를 실제 공유 DB(`fmc-tracer-pg`)에 아직 적용 안 함 — `load_graph`가 쓸 자리가 없다 |
| Silver·Gold DDL | 여전히 공백(W2-P3-01 §9 #4) — 팀 결정 필요 |
| 스케줄러·Helm 배포 | 이번엔 `dags test`(동기 실행)로만 검증 — 실제 스케줄러·웹서버 기동, k8s/ACA 배포는 P6~P7 |
