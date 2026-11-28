"""장애 주입 적중 평가 — 판정 결과를 시뮬레이터 manifest의 주입 이상(= 정답)과 맞춰 본다(FMC-NFR-03 원인 구간 일치율·오탐).

출처(J-6 복사 후 수정): 산출물/services/fmc-tracer/src/fmc_tracer/evaluate.py — 주기별 진단(timeline) 채점은 그대로.
수정: ① 입력을 (manifest, timeline)으로 받는다. ② ops.alert 행 채점(evaluate_alerts)을 더했다 —
      알람이 맞는 구간·상태로 났는지, 이상 창 밖이나 다른 구간으로 난 알람(오탐)이 있는지.
· outage(끊김) → 그 구간 down, delay(지연) → 그 구간 delayed(down까지 가면 과잉). 값 이상(drift 등)은 경로 판정 범위 밖.
"""

from __future__ import annotations

from datetime import timedelta

from .judge import DELAYED, DOWN
from .loader import parse_ts

EXPECTED = {"outage": DOWN, "delay": DELAYED}


def _windows(anomalies, grace_s):
    w = {}
    for a in anomalies:
        if a["type"] in EXPECTED:
            w.setdefault(a["equipment_id"], []).append(
                (a["hop_id"], parse_ts(a["start_ts"]), parse_ts(a["end_ts"]) + timedelta(seconds=grace_s)))
    return w


def evaluate(manifest: dict, timeline: list, grace_s: float = 60.0) -> dict:
    """timeline: .t .equipment_id .hop_id .state 를 가진 주기별 진단."""
    anomalies = manifest["anomalies"]
    cases = []
    for a in anomalies:
        if a["type"] not in EXPECTED:
            cases.append({"anomaly_id": a["anomaly_id"], "type": a["type"], "result": "범위 밖(값 판정)"})
            continue
        s, e = parse_ts(a["start_ts"]), parse_ts(a["end_ts"])
        steps = [r for r in timeline if r.equipment_id == a["equipment_id"] and s <= r.t <= e + timedelta(seconds=grace_s)]
        want = EXPECTED[a["type"]]
        hit = next((r for r in steps if r.hop_id == a["hop_id"] and r.state == want), None)
        others = [(b["hop_id"], parse_ts(b["start_ts"]), parse_ts(b["end_ts"]) + timedelta(seconds=grace_s))
                  for b in anomalies if b is not a and b["type"] in EXPECTED and b["equipment_id"] == a["equipment_id"]]
        wrong = sorted({f"{r.hop_id}:{r.state}" for r in steps if r.hop_id and r.hop_id != a["hop_id"]
                        and not any(r.hop_id == h and bs <= r.t <= be for h, bs, be in others)})
        over = a["type"] == "delay" and any(r.hop_id == a["hop_id"] and r.state == DOWN for r in steps)
        cases.append({
            "anomaly_id": a["anomaly_id"], "type": a["type"], "equipment_id": a["equipment_id"], "hop_id": a["hop_id"],
            "expected_state": want,
            "result": "맞음" if hit and not wrong and not over else ("부분" if hit else "놓침"),
            "detect_latency_s": round((hit.t - s).total_seconds(), 1) if hit else None,
            "wrong_hops": wrong, "over_escalated": over,
        })
    win = _windows(anomalies, grace_s)
    false_steps = [r for r in timeline if r.state in (DELAYED, DOWN)
                   and not any(bs <= r.t <= be for _, bs, be in win.get(r.equipment_id, []))]
    scored = [c for c in cases if c["result"] in ("맞음", "부분", "놓침")]
    return {"cases": cases, "correct": sum(c["result"] == "맞음" for c in scored), "scored": len(scored),
            "false_alarm_steps": len(false_steps), "steps": len(timeline),
            "false_alarm_examples": [(r.t.isoformat(), r.equipment_id, r.hop_id, r.state) for r in false_steps[:5]]}


def evaluate_alerts(manifest: dict, alerts: list[dict], grace_s: float = 60.0) -> dict:
    """alerts: ops.alert 행(at_ts datetime, equipment_id, hop_id, from_state, to_state)."""
    anomalies = [a for a in manifest["anomalies"] if a["type"] in EXPECTED]
    win = _windows(anomalies, grace_s)
    cases = []
    for a in anomalies:
        s, e = parse_ts(a["start_ts"]), parse_ts(a["end_ts"]) + timedelta(seconds=grace_s)
        hit = next((x for x in alerts if x["equipment_id"] == a["equipment_id"] and x["hop_id"] == a["hop_id"]
                    and x["to_state"] == EXPECTED[a["type"]] and s <= x["at_ts"] <= e), None)
        cases.append({"anomaly_id": a["anomaly_id"], "hit": hit is not None,
                      "at": hit["at_ts"].isoformat() if hit else None})
    raised = [x for x in alerts if x["to_state"] in (DELAYED, DOWN)]
    false_pos = [x for x in raised
                 if not any(x["hop_id"] == h and bs <= x["at_ts"] <= be for h, bs, be in win.get(x["equipment_id"], []))]
    five_items = all(x["equipment_id"] and x["hop_id"] and x["from_state"] in ("ok", DELAYED, DOWN)
                     and x["to_state"] in ("ok", DELAYED, DOWN) and x["at_ts"] for x in alerts)
    return {"cases": cases, "hit": sum(c["hit"] for c in cases), "scored": len(cases), "alerts": len(alerts),
            "raised": len(raised), "false_positive_alerts": len(false_pos),
            "false_positive_examples": [(x["at_ts"].isoformat(), x["equipment_id"], x["hop_id"], x["to_state"])
                                        for x in false_pos[:5]],
            "five_items_filled": five_items}
