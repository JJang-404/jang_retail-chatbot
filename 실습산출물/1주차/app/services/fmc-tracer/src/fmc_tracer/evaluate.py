"""진단 결과를 시뮬레이터 manifest의 주입 이상(= 정답)과 맞춰 본다.

· outage(끊김) → 그 구간을 down(끊김 의심)으로 짚어야 맞다.
· delay(지연)  → 그 구간을 delayed(지연)로 짚어야 맞다. down까지 가면 과잉으로 본다.
· drift(값 변화)는 수집 경로 판정이 아니라 FDC 값 판정 몫이라 이 트레이서의 범위 밖이다.
감지 지연 = 이상 시작부터 맞는 구간·상태로 처음 진단한 주기까지. 오탐 = 어느 이상 창(+여유)에도 속하지 않는 비정상 진단.
"""

from __future__ import annotations

from datetime import timedelta

from .judge import DELAYED, DOWN, OK
from .replay import ReplayResult, SimRun, parse_ts

EXPECTED = {"outage": DOWN, "delay": DELAYED}


def evaluate(sim: SimRun, res: ReplayResult, grace_s: float = 60.0) -> dict:
    anomalies = sim.manifest["anomalies"]
    cases, windows = [], {}
    for a in anomalies:
        if a["type"] not in EXPECTED:
            cases.append({"anomaly_id": a["anomaly_id"], "type": a["type"], "result": "범위 밖(FDC 값 판정)"})
            continue
        s, e = parse_ts(a["start_ts"]), parse_ts(a["end_ts"])
        windows.setdefault(a["equipment_id"], []).append((s, e + timedelta(seconds=grace_s)))
        steps = [r for r in res.timeline if r.equipment_id == a["equipment_id"] and s <= r.t <= e + timedelta(seconds=grace_s)]
        want = EXPECTED[a["type"]]
        hit = next((r for r in steps if r.hop_id == a["hop_id"] and r.state == want), None)
        # 다른 이상의 창 안에서 그 이상의 구간을 짚은 것은 이 이상의 오진이 아니다(여유 창이 다음 이상과 겹칠 때)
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
    false_alarm = [
        {"t": r.t.isoformat(), "equipment_id": r.equipment_id, "hop_id": r.hop_id, "state": r.state}
        for r in res.timeline
        if r.state in (DELAYED, DOWN) and not any(a <= r.t <= b for a, b in windows.get(r.equipment_id, []))
    ]
    scored = [c for c in cases if c["result"] in ("맞음", "부분", "놓침")]
    lat = sorted(c["detect_latency_s"] for c in scored if c["detect_latency_s"] is not None)
    steps_total = len(res.timeline)
    return {
        "run_id": res.run_id,
        "cases": cases,
        "correct": sum(c["result"] == "맞음" for c in scored),
        "scored": len(scored),
        "detect_latency_s": {"min": lat[0] if lat else None, "max": lat[-1] if lat else None, "values": lat},
        "false_alarm_steps": len(false_alarm),
        "false_alarm_rate": round(len(false_alarm) / steps_total, 4) if steps_total else 0,
        "false_alarm_examples": false_alarm[:10],
        "alerts": len(res.alerts),
        "bronze_loaded": res.loaded,
        "bronze_duplicates_ignored": res.duplicates,
    }
