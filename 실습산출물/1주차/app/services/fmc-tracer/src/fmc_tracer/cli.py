"""fmc-tracer 명령.

    uv run fmc-tracer --sim-out ../fmc-simulator/sample                       # 빠르게 끝까지 + 평가
    uv run fmc-tracer --sim-out ../fmc-simulator/sample --map-meta out/map_meta.json        # 지도 빌드 입력만 쓰고 끝
    uv run fmc-tracer --sim-out ../fmc-simulator/sample --status <status.json> --speed 10   # 지도와 함께 10배속 시연
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import db
from .evaluate import evaluate
from .judge import Rules
from .replay import SimRun, map_metadata, run


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fmc-tracer", description="FMC 트레이서 불릿: 적재 → 판정 → 진단 → 알림 → 지도")
    p.add_argument("--sim-out", required=True, help="fmc-sim 출력 폴더(trace.jsonl·heartbeat.jsonl·manifest.json)")
    p.add_argument("--run-id", default="tracer-sample")
    p.add_argument("--status", type=Path, help="수집 경로 지도가 읽는 status.json 경로")
    p.add_argument("--report", type=Path, default=Path("out"), help="평가 결과 폴더")
    p.add_argument("--step", type=float, default=5.0, help="적재·판정 주기(초, 시뮬레이션 시각)")
    p.add_argument("--speed", type=float, default=0.0, help="실제 시간 배속(0 = 기다리지 않음)")
    p.add_argument("--delayed-x", type=float, default=2.0)
    p.add_argument("--down-x", type=float, default=5.0)
    p.add_argument("--recover-k", type=int, default=2)
    p.add_argument("--reload-twice", action="store_true", help="같은 묶음을 두 번 넣어 멱등 확인")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--map-meta", type=Path, help="수집 경로 지도 빌드 입력(JSON)을 쓰고 끝낸다(DB 불필요)")
    a = p.parse_args(argv)

    sim = SimRun.read(a.sim_out)
    rules = Rules(a.delayed_x, a.down_x, a.recover_k)
    if a.map_meta:
        a.map_meta.parent.mkdir(parents=True, exist_ok=True)
        a.map_meta.write_text(json.dumps(map_metadata(sim, rules, a.step), ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
        print(f"지도 메타데이터: {a.map_meta}  → 지도 폴더에서 npm run build -- <이 경로>")
        return 0
    with db.connect() as conn:
        res = run(sim, conn, a.run_id, rules, a.step, status_path=a.status, speed=a.speed,
                  echo=(lambda *_: None) if a.quiet else print, reload_twice=a.reload_twice)
    ev = evaluate(sim, res)
    a.report.mkdir(parents=True, exist_ok=True)
    (a.report / "evaluation.json").write_text(json.dumps(ev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (a.report / "alerts.json").write_text(json.dumps(res.alerts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n평가: 정답 {ev['correct']}/{ev['scored']} · 감지 지연 {ev['detect_latency_s']['values']}초 · "
          f"오탐 주기 {ev['false_alarm_steps']}({ev['false_alarm_rate']:.1%}) · 알림 {ev['alerts']}건 · "
          f"Bronze 적재 {ev['bronze_loaded']}건(중복 무시 {ev['bronze_duplicates_ignored']}건)")
    for c in ev["cases"]:
        print(f"  {c['anomaly_id']} {c['type']}: {c['result']}"
              + (f" — {c.get('detect_latency_s')}초" if c.get("detect_latency_s") is not None else "")
              + (f" · 다른 구간 {c['wrong_hops']}" if c.get("wrong_hops") else ""))
    return 0 if ev["correct"] == ev["scored"] and ev["false_alarm_steps"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
