"""2주차 Airflow DAG(fmc_ingest) 재처리 진입점 — 신규(2026-11-28, P4).

출처(J-6): 새 판정 규칙을 만들지 않는다(ADR-203). 모두 이미 있는 함수를 그대로 부른다 —
  경로: service.FmcData.path_result(run_id, equipment_id, as_of) → repo.path_input + path_engine.judge_path
  값:   value_judge.judgement(equipment_id, rows, baseline_n, run_n, min_samples, recover_k) — repo.value_rows가 입력을 만든다
  전이(ops.alert 적재): alerts.transition_rows(경로)·alerts.value_alert_row(값) — repo.insert_alerts로 쓴다

W2-P3-01 §2.5 결정: 이 모듈은 FC-10(fmc-tracer)이 아니라 FC-09(이 서비스)의 path_engine.py를 부른다 —
  fmc-tracer의 judge.py에는 없는 '늦게 도착'(latency_s) 규칙이 여기에만 있기 때문이다(정본 드리프트, 팀 결정 대기).

now() 금지(R3, W2-P3-01 §6 R3): as_of는 호출자(Airflow init_run 태스크)가 데이터 구간 끝으로 정해 넘긴다.
이 모듈은 datetime.now()를 쓰지 않는다.

Silver·Gold 적재는 아직 하지 않는다 — DDL이 없다(W2-P3-01 §9 #4, 정본 결정 대기). 이 모듈은 ops.alert(이미 있는 표)
까지만 쓴다. 그래프(graph.node·graph.edge) 적재는 이 모듈의 범위 밖이다(W2-P3-02, 별도 태스크).

CLI (DAG 태스크가 subprocess로 부른다 — 이 서비스의 uv 가상환경 안에서 실행):
    python -m fmc_data.batch_dag judge-path  --run-id R --as-of 2026-11-28T00:00:00Z --out path.json
    python -m fmc_data.batch_dag judge-value --run-id R --as-of 2026-11-28T00:00:00Z --out value.json
    python -m fmc_data.batch_dag load-alerts --run-id R --as-of 2026-11-28T00:00:00Z --path-json path.json --value-json value.json --out report.json [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from .alerts import VALUE_ANOMALY, VALUE_OK, transition_rows, value_alert_row, value_states
from .config import Settings, load_settings
from .judge import OK as PATH_OK
from .judge import PENDING as PATH_PENDING
from .path_engine import build_spec
from .repo import PgRepo, Repo
from .service import FmcData
from .value_judge import judgement as value_judgement


def parse_ts(s: str) -> datetime:
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---- judge-path ----

def judge_path_all(repo: Repo, settings: Settings, run_id: str, as_of: datetime) -> dict:
    """설비마다 PathResult를 구해 진단·구간 상태(다중 결함 faults[])를 JSON으로 낸다."""
    fmc = FmcData(repo, settings)
    out: dict[str, dict] = {}
    skipped = 0
    for eq in repo.equipment_ids(run_id):
        r = fmc.path_result(run_id, eq, as_of)
        if r is None:
            skipped += 1
            continue
        faults = [{"hop_id": h.hop_id, "hop_kind": h.hop_kind, "state": h.state, "latency_s": h.latency_s,
                   "by_latency": h.by_latency} for h in r.hops if h.state != PATH_OK]
        out[eq] = {
            "cause_hop_id": r.diagnosis.hop_id,
            "state": r.diagnosis.state,
            "message": r.diagnosis.message,
            "faults": faults,
            "hops": [{"hop_id": h.hop_id, "hop_kind": h.hop_kind, "state": h.state} for h in r.hops],
        }
    return {"run_id": run_id, "as_of": iso(as_of), "equipment_judged": len(out), "equipment_skipped": skipped,
            "equipment": out}


# ---- judge-value ----

def judge_value_all(repo: Repo, settings: Settings, run_id: str, as_of: datetime) -> dict:
    """설비마다 value_judge.judgement()(루프 없는 배치 값 판정)를 불러 계통별(anomalies[]) 결과를 JSON으로 낸다."""
    out: dict[str, dict] = {}
    skipped = 0
    for eq in repo.equipment_ids(run_id):
        rows = repo.value_rows(run_id, eq, settings.value_step, as_of)
        if not rows:
            skipped += 1
            continue
        j = value_judgement(eq, rows, settings.baseline_wafers, None, settings.value_min_samples, settings.recover_k)
        out[eq] = j
    return {"run_id": run_id, "as_of": iso(as_of), "equipment_judged": len(out), "equipment_skipped": skipped,
            "equipment": out}


# ---- load-alerts (= 설계서 load_silver_gold 중 ops.alert 쓰기 부분) ----

def _prev_path_state(rows: list[dict], eq: str) -> tuple[str | None, str]:
    """last_alert_states(VALUE 제외) 중 그 설비의 가장 최근 행 → (hop_id, state). 없으면 (None, 'ok')."""
    cands = [r for r in rows if r["equipment_id"] == eq and r.get("hop_id") != "VALUE"]
    if not cands:
        return None, PATH_OK
    last = max(cands, key=lambda r: r["at_ts"])
    return last.get("hop_id"), last.get("to_state", PATH_OK)


def load_alerts(repo: Repo, run_id: str, as_of: datetime, path_judged: dict, value_judged: dict,
                dry_run: bool = False) -> dict:
    """path·value 판정 JSON → ops.alert 전이 행 계산·적재(dry_run이면 계산만). Silver·Gold는 쓰지 않는다(§9 #4, 공백)."""
    prior = repo.last_alert_states(run_id)
    v_states = value_states(prior)
    rows: list[dict] = []
    path_transitions = value_transitions = 0

    for eq, pj in path_judged.get("equipment", {}).items():
        if pj["state"] == PATH_PENDING:
            continue
        prev = _prev_path_state(prior, eq)
        # build_spec이 쓰는 라벨(사람이 읽는 구간 이름) — 진단 메시지는 이미 pj["message"]에 사람 문장으로 있다.
        labels = {h["hop_id"]: h["hop_kind"] for h in pj.get("hops", [])}
        from .judge import Diagnosis
        d = Diagnosis(eq, pj["cause_hop_id"], pj["state"], pj["message"])
        new_rows = transition_rows(as_of, eq, prev, d, labels)
        rows.extend(new_rows)
        path_transitions += len(new_rows)

    for eq, vj in value_judged.get("equipment", {}).items():
        cur_groups = {a["group"]: a for a in vj.get("anomalies", [])}
        prior_groups = v_states.get(eq, {})
        for g, items in cur_groups.items():
            was_anomaly = prior_groups.get(g, {}).get("to_state") == VALUE_ANOMALY
            if not was_anomaly:
                since = items.get("since")
                t = parse_ts(since) if since else as_of
                rows.append(value_alert_row(t, eq, VALUE_ANOMALY, items, g))
                value_transitions += 1
        for g, prev_row in prior_groups.items():
            if prev_row.get("to_state") == VALUE_ANOMALY and g not in cur_groups:
                rows.append(value_alert_row(as_of, eq, VALUE_OK, None, g))
                value_transitions += 1

    if rows and not dry_run:
        repo.insert_alerts(run_id, rows)

    return {"run_id": run_id, "as_of": iso(as_of), "dry_run": dry_run, "alerts_written": 0 if dry_run else len(rows),
            "alerts_computed": len(rows), "path_transitions": path_transitions, "value_transitions": value_transitions,
            "note": "silver·gold 미적재(DDL 공백, W2-P3-01 §9 #4) — ops.alert만 썼다"}


def _repo(dsn: str | None) -> tuple[Repo, Settings]:
    s = load_settings()
    r = PgRepo(dsn or s.pg_dsn)
    return r, s


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fmc-data-batch-dag")
    p.add_argument("--dsn", help="PostgreSQL DSN(생략하면 FMC_PG_DSN)")
    sub = p.add_subparsers(dest="cmd", required=True)

    jp = sub.add_parser("judge-path")
    jp.add_argument("--run-id", required=True)
    jp.add_argument("--as-of", required=True)
    jp.add_argument("--out", required=True)

    jv = sub.add_parser("judge-value")
    jv.add_argument("--run-id", required=True)
    jv.add_argument("--as-of", required=True)
    jv.add_argument("--out", required=True)

    la = sub.add_parser("load-alerts")
    la.add_argument("--run-id", required=True)
    la.add_argument("--as-of", required=True)
    la.add_argument("--path-json", required=True)
    la.add_argument("--value-json", required=True)
    la.add_argument("--out", required=True)
    la.add_argument("--dry-run", action="store_true")

    a = p.parse_args(argv)
    repo, settings = _repo(a.dsn)
    if a.as_of == "auto":
        # R3("now() 금지"): 벽시계가 아니라 그 run_id가 실제로 적재된 데이터의 끝(max ingested_ts)을 쓴다.
        found = repo.max_ingested(a.run_id)
        if found is None:
            print(json.dumps({"error": f"run_id {a.run_id}: bronze 행 없음"}), file=sys.stderr)
            return 1
        as_of = found
    else:
        as_of = parse_ts(a.as_of)

    if a.cmd == "judge-path":
        result = judge_path_all(repo, settings, a.run_id, as_of)
    elif a.cmd == "judge-value":
        result = judge_value_all(repo, settings, a.run_id, as_of)
    else:
        with open(a.path_json, encoding="utf-8") as f:
            path_judged = json.load(f)
        with open(a.value_json, encoding="utf-8") as f:
            value_judged = json.load(f)
        result = load_alerts(repo, a.run_id, as_of, path_judged, value_judged, dry_run=a.dry_run)

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
