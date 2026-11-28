"""장애 주입 적중 시험 — 시뮬레이터 출력을 실제 PostgreSQL에 재생하고, 주기마다 fmc-data HTTP API로 원인 구간을 물어 정답과 맞춘다.

    FMC_DATA_TEST_DSN=postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402 \
      uv run python scripts/hit_test.py --sim <폴더> [--sim <폴더> ...] [--json out.json] [--md out.md]

한 데이터셋마다:
  1. 같은 run_id 행을 지우고(시험 전용 DB) 적재 Job(loader.run)으로 5초 주기 재생 — Bronze 적재 + 상태 전이 알람(ops.alert) 기록.
  2. 주기마다 GET /api/fmc/equipment/{id}/path 를 고정 시계(그 주기 시각)로 불러 원인 구간을 받는다.
     적재 Job이 알람을 정한 판정과 API 응답이 한 번이라도 다르면 실패로 센다(api_mismatch).
  3. API 주기별 진단을 정답(manifest anomalies)과 채점(evaluate) + GET /api/fmc/alerts 로 받은 알람을 채점(evaluate_alerts).
종료 코드 0 = 모든 경로 이상 원인 구간 일치(FMC-NFR-03 100%) · 오탐 0 · API 불일치 0.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fmc_data.config import load_settings  # noqa: E402
from fmc_data.evaluate import evaluate, evaluate_alerts  # noqa: E402
from fmc_data.loader import SimRun, Step, parse_ts, run  # noqa: E402
from fmc_data.main import create_app  # noqa: E402
from fmc_data.repo import PgRepo  # noqa: E402
from fmc_data.service import FmcData  # noqa: E402

KIND = {"outage": "끊김", "delay": "지연"}
HOP_WORD = {"COL": "수집기", "LINK": "통신(LINK)", "EQP": "장비 PC"}


class MutableClock:
    t: datetime | None = None

    def __call__(self, _rid):
        return self.t


def replay(sim_dir: Path, dsn: str) -> dict:
    s = load_settings({**os.environ, "FMC_PG_DSN": dsn})
    repo = PgRepo(dsn, s.pg_connect_timeout_s)
    sim = SimRun.read(sim_dir)
    rid = f"hit-{sim_dir.name}"
    repo.reset_run(rid)
    clock = MutableClock()
    client = TestClient(create_app(s, repo, clock))
    api_timeline: list[Step] = []
    mismatch: list[tuple] = []

    def on_step(t, eq, d):
        clock.t = t
        r = client.get(f"/api/fmc/equipment/{eq}/path", params={"run_id": rid}, headers={"X-Request-Id": f"{rid}-{t:%H%M%S}-{eq}"})
        r.raise_for_status()
        dg = r.json()["diagnosis"]
        api_timeline.append(Step(t, eq, dg["hop_id"], dg["state"]))
        if (dg["hop_id"], dg["state"]) != (d.hop_id, d.state):
            mismatch.append((t.isoformat(), eq, (d.hop_id, d.state), (dg["hop_id"], dg["state"])))

    res = run(sim, repo, FmcData(repo, s, clock=lambda _r: clock.t), rid, s.step_s, on_step=on_step,
              echo=lambda *_: None)
    clock.t = sim.end
    alerts = client.get("/api/fmc/alerts", params={"run_id": rid, "limit": 1000}).json()["items"]
    for a in alerts:
        a["at_ts"] = parse_ts(a["at_ts"])
    ev = evaluate(sim.manifest, api_timeline)
    ea = evaluate_alerts(sim.manifest, alerts)
    return {"dataset": sim_dir.name, "run_id": rid, "manifest": sim.manifest, "eval": ev, "alerts_eval": ea,
            "api_calls": len(api_timeline), "api_mismatch": mismatch, "loaded": res.loaded,
            "duplicates": res.duplicates, "rejected": sim.rejected, "alerts": len(alerts)}


def hop_word(hop: str) -> str:
    return next((w for k, w in HOP_WORD.items() if hop.startswith(k)), hop)


def markdown(results: list[dict]) -> str:
    out = ["| 데이터셋 | 이상 | 주입 장애 | 정답(구간·상태) | API 판정 | 감지 지연(초) | ops.alert | 일치 |",
           "|---|---|---|---|---|---|---|---|"]
    for r in results:
        al = {c["anomaly_id"]: c for c in r["alerts_eval"]["cases"]}
        for c in r["eval"]["cases"]:
            if "expected_state" not in c:
                continue
            a = al[c["anomaly_id"]]
            got = c["hop_id"] + ":" + c["expected_state"] if c["result"] == "맞음" else f"{c['result']} {c['wrong_hops']}"
            out.append(f"| {r['dataset']} | {c['anomaly_id']} | {hop_word(c['hop_id'])} {KIND[c['type']]} | "
                       f"{c['hop_id']}:{c['expected_state']} | {got} | {c['detect_latency_s']} | "
                       f"{'기록 ' + a['at'][11:19] if a['hit'] else '없음'} | {'O' if c['result'] == '맞음' and a['hit'] else 'X'} |")
    out += ["", "| 데이터셋 | 원인 구간 일치 | 오탐(주기) | 오탐(알람) | 알람 행 | API 호출 | API≠적재 판정 | 적재 / 중복 / 거부 |",
            "|---|---|---|---|---|---|---|---|"]
    for r in results:
        e, a = r["eval"], r["alerts_eval"]
        out.append(f"| {r['dataset']} | {e['correct']}/{e['scored']} | {e['false_alarm_steps']}/{e['steps']} | "
                   f"{a['false_positive_alerts']} | {r['alerts']} | {r['api_calls']} | {len(r['api_mismatch'])} | "
                   f"{r['loaded']} / {r['duplicates']} / {r['rejected']} |")
    tot_c = sum(r["eval"]["correct"] for r in results)
    tot_s = sum(r["eval"]["scored"] for r in results)
    fa = sum(r["eval"]["false_alarm_steps"] + r["alerts_eval"]["false_positive_alerts"] for r in results)
    out.append(f"\n합계: 원인 구간 일치 {tot_c}/{tot_s} ({tot_c / tot_s:.0%}) · 오탐 {fa} · "
               f"API≠적재 판정 {sum(len(r['api_mismatch']) for r in results)}")
    return "\n".join(out)


def passed(results: list[dict]) -> bool:
    return all(r["eval"]["correct"] == r["eval"]["scored"] and r["alerts_eval"]["hit"] == r["alerts_eval"]["scored"]
               and r["eval"]["false_alarm_steps"] == 0 and r["alerts_eval"]["false_positive_alerts"] == 0
               and not r["api_mismatch"] and r["alerts_eval"]["five_items_filled"] for r in results)


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--sim", action="append", type=Path, required=True)
    p.add_argument("--json", type=Path)
    p.add_argument("--md", type=Path)
    a = p.parse_args(argv)
    dsn = os.environ.get("FMC_DATA_TEST_DSN")
    if not dsn:
        print("FMC_DATA_TEST_DSN 없음 — 시험 전용 DB를 지정한다(운영 DB 금지)", file=sys.stderr)
        return 2
    results = [replay(d, dsn) for d in a.sim]
    md = markdown(results)
    print(md)
    if a.md:
        a.md.write_text(md + "\n", encoding="utf-8")
    if a.json:
        a.json.write_text(json.dumps([{k: v for k, v in r.items() if k != "manifest"} for r in results],
                                     ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return 0 if passed(results) else 1


if __name__ == "__main__":
    sys.exit(main())
