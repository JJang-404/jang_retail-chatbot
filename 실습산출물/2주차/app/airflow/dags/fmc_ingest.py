"""fmc_ingest — FMC 2주차 DAG (W2-P3-01 설계서, 2026-11-28 P4 구현 1차)

설계 근거: jang_retail-chatbot/실습산출물/2주차/P3_설계/W2-P3-01_파이프라인설계서.md
ADR-205(제안, 같은 문서 §2): 로직은 fmc-tracer(FC-10)·fmc-data(FC-09)에 둔다. 이 DAG는 그 서비스를
각자의 uv 가상환경에서 subprocess로 부르기만 한다(새 판정 규칙을 만들지 않는다).

구현 범위(이번 1차 — 정직하게 표시, R-6):
  · 설비 줄기(init_run~publish_report, abort_equipment 포함): **실제 구현**. fmc-sim/fmc-validate/fmc_tracer.load_job/
    fmc_data.batch_dag(judge-path·judge-value·load-alerts)를 그대로 부른다. load_bronze 이후 as_of는 "auto"
    (그 run_id 데이터의 max ingested_ts) — now() 쓰지 않는다(R3).
  · 문서 줄기(extract_docs~swap_alias, extract_graph·load_graph 포함): **구조만**. Mermaid 그래프·트리거 규칙은
    설계서 §4와 똑같이 맞췄지만 태스크 본문은 "미구현"만 적고 바로 성공한다(ES·Qdrant 색인·LiteLLM 호출·그래프 DDL
    적용은 각각 더 큰 후속 작업 — W2-P3-02 §9 그래프는 팀 결정 대기, 색인은 컨테이너냐 AI Search냐 §9 D-9 참고).
  · Silver·Gold 테이블 적재: 안 한다(DDL 자체가 없음, §9 #4) — load_silver_gold는 ops.alert까지만 쓴다
    (fmc_data.batch_dag.load_alerts, 이름은 설계서를 따르되 실제로는 'load_alerts' 서브커맨드).

검증: W2-P4-01_DAG구현.md·_검증.md (jang_retail-chatbot/실습산출물/2주차/P4_개발/).
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.sdk import Param, TriggerRule, dag, get_current_context, task, task_group
from airflow.sdk.exceptions import AirflowSkipException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from subprocess_utils import SERVICES_DIR, TaskSubprocessError, last_json_line, run_uv  # noqa: E402

RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"
# 절대 경로로 둔다 — uv run --project는 그 프로젝트의 venv만 바꾸고 subprocess의 cwd는 안 바꾼다(실측으로 확인, 2026-11-28).
SIM_CONFIG = str(SERVICES_DIR / "fmc-simulator" / "config" / "sample.yaml")


def _run_dir(run_id: str) -> Path:
    d = RUNS_DIR / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


@dag(
    dag_id="fmc_ingest",
    schedule=None,
    start_date=pendulum.datetime(2026, 11, 1, tz="UTC"),
    catchup=False,
    tags=["fmc", "w2-p4", "W2-P3-01"],
    params={
        "scale": Param("small", type="string", enum=["small", "medium", "large"]),
        "seed": Param(42, type="integer"),
        "scenario": Param("mixed", type="string"),
        "chunk_strategy": Param("by_type", type="string"),
        "index_version": Param("v2", type="string"),
        "dry_run": Param(True, type="boolean"),
        "lane": Param("both", type="string", enum=["equipment", "docs", "both"]),
        "run_id": Param("", type="string", description="비우면 conf+데이터 구간으로 자동 계산(멱등)"),
    },
)
def fmc_ingest():
    # ---------------- 공통 ----------------
    @task()
    def init_run() -> dict:
        """설계서 §5-1 init_run: 같은 conf → 같은 run_id(멱등 키). now() 안 씀 — logical date를 쓴다(R3)."""
        ctx = get_current_context()
        params = ctx["params"]
        data_end = ctx["dag_run"].logical_date if ctx.get("dag_run") else ctx["logical_date"]
        if params.get("run_id"):
            run_id = params["run_id"]
        else:
            key = json.dumps({k: params[k] for k in ("scale", "seed", "scenario")}, sort_keys=True) + str(data_end)
            run_id = "w2p4-" + hashlib.sha1(key.encode()).hexdigest()[:10]
        out = {"run_id": run_id, "logical_date": str(data_end), "params": dict(params)}
        (_run_dir(run_id) / "init_run.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
        return out

    # ---------------- 설비 줄기 ----------------
    @task(retries=1, retry_delay=timedelta(seconds=30), execution_timeout=timedelta(minutes=10))
    def extract_sim(init: dict) -> dict:
        if init["params"]["lane"] not in ("equipment", "both"):
            raise AirflowSkipException("lane=docs — 설비 줄기 건너뜀")
        run_id = init["run_id"]
        out_dir = _run_dir(run_id) / "sim_out"
        args = ["fmc-sim", "--config", SIM_CONFIG, "--out", str(out_dir), "--seed", str(init["params"]["seed"])]
        stdout = run_uv("fmc-simulator", args, timeout_s=600)
        manifest = json.loads((out_dir / "manifest.json").read_text())
        return {"run_id": run_id, "out_dir": str(out_dir), "stdout": stdout.strip(), "manifest_counts": {
            k: manifest.get(k) for k in ("trace_count", "heartbeat_count", "event_count") if k in manifest}}

    @task(execution_timeout=timedelta(minutes=5))
    def validate_contract(sim: dict) -> dict:
        """차단: 계약 위반 1건이라도 있으면 실패(F007-AC1) — fmc-validate 종료 코드가 그대로 태스크 실패가 된다."""
        out_dir = Path(sim["out_dir"])
        paths = [str(p) for p in out_dir.glob("*.jsonl")]
        stdout = run_uv("fmc-simulator", ["fmc-validate", *paths], timeout_s=300)
        return {"run_id": sim["run_id"], "out_dir": sim["out_dir"], "report": stdout.strip()}

    @task(retries=3, retry_delay=timedelta(seconds=30), execution_timeout=timedelta(minutes=15))
    def load_bronze(validated: dict) -> dict:
        run_id = validated["run_id"]
        stdout = run_uv("fmc-tracer", ["python", "-m", "fmc_tracer.load_job", "--sim-out", validated["out_dir"],
                                        "--run-id", run_id, "--passes", "1"], timeout_s=900)
        return last_json_line(stdout) | {"run_id": run_id}

    @task(trigger_rule=TriggerRule.ONE_FAILED, execution_timeout=timedelta(minutes=1))
    def abort_equipment(init: dict) -> dict:
        ctx = get_current_context()
        return {"run_id": init["run_id"], "aborted": True, "rows_loaded": 0,
                "reason": "validate_contract 또는 load_bronze 실패 — 쓰기 0건(§5-1 abort_equipment)",
                "ti": str(ctx["ti"].task_id)}

    @task(retries=2, retry_delay=timedelta(seconds=30), execution_timeout=timedelta(minutes=15))
    def judge_path(loaded: dict) -> dict:
        run_id = loaded["run_id"]
        out = _run_dir(run_id) / "judge_path.json"
        run_uv("fmc-data", ["python", "-m", "fmc_data.batch_dag", "judge-path", "--run-id", run_id,
                            "--as-of", "auto", "--out", str(out)], timeout_s=900)
        return json.loads(out.read_text())

    @task(retries=2, retry_delay=timedelta(seconds=30), execution_timeout=timedelta(minutes=15))
    def judge_value(loaded: dict, _after: dict) -> dict:
        """_after = judge_path 결과(안 씀) — 일부러 뒤에 둔다. judge_path와 같은 fmc-data uv 프로젝트를 동시에
        부르면 uv가 venv를 서로 레이스해 간헐적 ModuleNotFoundError가 났다(2026-11-28 실측, --frozen·VIRTUAL_ENV
        제거로도 안 없어짐) — 두 판정이 서로 다른 설비를 보므로 로직상 선후 관계는 없지만, 같은 uv 프로젝트를 쓰는
        한 순서를 둬 동시 호출을 막는다."""
        run_id = loaded["run_id"]
        out = _run_dir(run_id) / "judge_value.json"
        run_uv("fmc-data", ["python", "-m", "fmc_data.batch_dag", "judge-value", "--run-id", run_id,
                            "--as-of", "auto", "--out", str(out)], timeout_s=900)
        return json.loads(out.read_text())

    @task(retries=2, retry_delay=timedelta(seconds=30), execution_timeout=timedelta(minutes=10))
    def load_silver_gold(path_j: dict, value_j: dict, init: dict) -> dict:
        """ops.alert 전이 행만 쓴다 — Silver·Gold 적재는 DDL 공백이라 안 한다(§9 #4, 정직하게 표시)."""
        run_id = init["run_id"]
        run_dir = _run_dir(run_id)
        path_file, value_file = run_dir / "judge_path.json", run_dir / "judge_value.json"
        path_file.write_text(json.dumps(path_j, ensure_ascii=False))
        value_file.write_text(json.dumps(value_j, ensure_ascii=False))
        out = run_dir / "load_alerts.json"
        args = ["python", "-m", "fmc_data.batch_dag", "load-alerts", "--run-id", run_id, "--as-of", "auto",
                "--path-json", str(path_file), "--value-json", str(value_file), "--out", str(out)]
        if init["params"]["dry_run"]:
            args.append("--dry-run")
        run_uv("fmc-data", args, timeout_s=600)
        return json.loads(out.read_text())

    # ---------------- 문서 줄기(구조만 — §4 그래프와 동일하게, 본문은 미구현) ----------------
    def _stub(name: str, init: dict) -> dict:
        if init["params"]["lane"] not in ("docs", "both"):
            raise AirflowSkipException(f"lane={init['params']['lane']} — 문서 줄기 건너뜀")
        return {"task": name, "implemented": False, "note": "W2-P4-01 1차 범위 밖 — 구조만(§4), P4 후속"}

    @task()
    def extract_docs(init: dict) -> dict:
        return _stub("extract_docs", init)

    @task()
    def check_license(docs: dict) -> dict:
        return {**docs, "task": "check_license", "implemented": False}

    @task()
    def extract_text(lic: dict) -> dict:
        return {**lic, "task": "extract_text", "implemented": False}

    @task()
    def chunk_documents(text: dict) -> dict:
        return {**text, "task": "chunk_documents", "implemented": False}

    @task()
    def extract_graph(chunks: dict) -> dict:
        return {**chunks, "task": "extract_graph", "implemented": False}

    @task()
    def load_graph(graph: dict) -> dict:
        return {**graph, "task": "load_graph", "implemented": False}

    @task()
    def embed_chunks(chunks: dict) -> dict:
        return {**chunks, "task": "embed_chunks", "implemented": False}

    @task()
    def index_es(emb: dict) -> dict:
        return {**emb, "task": "index_es", "implemented": False}

    @task()
    def index_qdrant(emb: dict) -> dict:
        return {**emb, "task": "index_qdrant", "implemented": False}

    @task()
    def verify_index(es: dict, qd: dict) -> dict:
        return {"task": "verify_index", "implemented": False, "passed": True}

    @task()
    def swap_alias(verified: dict) -> dict:
        return {**verified, "task": "swap_alias", "implemented": False}

    @task(trigger_rule=TriggerRule.ONE_FAILED)
    def hold_alias(init: dict) -> dict:
        return {"run_id": init["run_id"], "task": "hold_alias", "held": True}

    # ---------------- 리포트 ----------------
    @task(trigger_rule=TriggerRule.ALL_DONE, retries=2, retry_delay=timedelta(seconds=10))
    def publish_report(init: dict, gold: dict | None, abort: dict | None,
                       swapped: dict | None, held: dict | None, graphed: dict | None) -> dict:
        run_id = init["run_id"]
        report = {
            "run_id": run_id, "params": init["params"],
            "equipment_lane": gold if gold else (abort if abort else {"status": "skipped"}),
            "docs_lane": {"swap_alias": swapped, "hold_alias": held, "load_graph": graphed},
        }
        run_dir = _run_dir(run_id)
        (run_dir / "run_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        md = [f"# fmc_ingest 실행 리포트 — {run_id}", "", f"- 설비 줄기: {report['equipment_lane']}", "",
              f"- 문서 줄기: {report['docs_lane']}"]
        (run_dir / "run_report.md").write_text("\n".join(md))
        return report

    # ---------------- 의존성(§4 Mermaid와 1:1) ----------------
    init = init_run()
    sim = extract_sim(init)
    validated = validate_contract(sim)
    loaded = load_bronze(validated)
    aborted = abort_equipment(init)
    [validated, loaded] >> aborted  # one_failed이 반응할 간선(설계서 §4 "차단" 경로) — 값은 init만 쓴다
    pj = judge_path(loaded)
    vj = judge_value(loaded, pj)
    gold = load_silver_gold(pj, vj, init)

    docs = extract_docs(init)
    lic = check_license(docs)
    text = extract_text(lic)
    chunks = chunk_documents(text)
    graph_e = extract_graph(chunks)
    graph_l = load_graph(graph_e)
    emb = embed_chunks(chunks)
    es = index_es(emb)
    qd = index_qdrant(emb)
    verified = verify_index(es, qd)
    swapped = swap_alias(verified)
    held = hold_alias(init)
    [lic, verified] >> held  # one_failed이 반응할 간선(check_license·verify_index 차단) — 값은 init만 쓴다

    publish_report(init, gold, aborted, swapped, held, graph_l)


fmc_ingest()
