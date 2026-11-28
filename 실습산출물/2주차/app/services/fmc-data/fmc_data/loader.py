"""적재·판정 Job(FC-10 몫, 1주차는 이 패키지 안 CLI) — 시뮬레이터 출력을 시간 순서대로 Bronze에 넣고,
주기마다 조회 API와 같은 판정(service.path_result)으로 원인 구간을 구해 상태 전이 알람(ops.alert)을 남긴다.

    uv run python -m fmc_data.loader --sim-out <fmc-sim 출력 폴더> --run-id demo [--reset]

한 주기(FMC_STEP_S, 시뮬레이션 시각):
  1. 수신 시각 ≤ t 인 레코드를 Bronze에 추가(적재 시각 = t, collect_id 중복은 무시 — FMC-F007-AC2).
  2. 설비마다 판정 시각 t의 경로 상태를 DB에서 다시 계산(조회 API와 같은 코드).
  3. 원인 판정이 바뀌면 상태 전이 행을 ops.alert에 기록(FMC-F001-AC4, alerts.py).
판정은 시뮬레이션 끝 시각까지만 한다(끝난 뒤의 침묵은 장애가 아님 — 트레이서와 같음). 늦게 온 레코드는 tail 동안 마저 적재한다.
출처(J-6 복사 후 수정): 산출물/services/fmc-tracer/src/fmc_tracer/replay.py ``SimRun.read``·``run`` 주기 구조.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .alerts import AlertRecorder
from .config import load_settings
from .judge import Diagnosis
from .repo import PgRepo
from .service import FmcData, iso

REQUIRED = {"trace": ("collect_id", "equipment_id", "svid", "event_ts", "received_ts"),
            "heartbeat": ("collect_id", "equipment_id", "hop_id", "hb_kind", "expected_interval_s", "received_ts")}


def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


@dataclass
class SimRun:
    manifest: dict
    records: list[dict]  # 수신 시각 순(trace·heartbeat). event는 Bronze 테이블이 없어 읽지 않음(G-2)
    equipment: list[str]
    start: datetime
    end: datetime
    rejected: int = 0

    @classmethod
    def read(cls, out_dir: str | Path) -> "SimRun":
        out = Path(out_dir)
        man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        recs, bad = [], 0
        for name in ("trace.jsonl", "heartbeat.jsonl"):
            with (out / name).open(encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    r = json.loads(line)
                    need = REQUIRED.get(r.get("record_type"))
                    if need is None or any(r.get(k) is None for k in need):
                        bad += 1  # 필수 필드 없는 레코드는 적재하지 않는다(FMC-F007-AC1의 최소 검사 — 전체 스키마 검사는 fmc-validate)
                        continue
                    recs.append(r)
        recs.sort(key=lambda r: (r["received_ts"], r["collect_id"]))
        eqs = [e["id"] for e in man["topology"]["equipment"]]
        return cls(man, recs, eqs, parse_ts(man["sim_start_ts"]), parse_ts(man["sim_end_ts"]), bad)


@dataclass
class Step:
    t: datetime
    equipment_id: str
    hop_id: str | None
    state: str


@dataclass
class LoadResult:
    run_id: str
    timeline: list[Step] = field(default_factory=list)
    alerts: list[dict] = field(default_factory=list)
    loaded: int = 0
    duplicates: int = 0


def run(sim: SimRun, repo: PgRepo, svc: FmcData, run_id: str, step_s: float = 5.0, tail_s: float = 60.0,
        reload_twice: bool = False, on_step: Callable[[datetime, str, Diagnosis], None] | None = None,
        echo=print) -> LoadResult:
    res = LoadResult(run_id)
    rec = AlertRecorder()
    i, n = 0, len(sim.records)
    t = sim.start + timedelta(seconds=step_s)
    stop = sim.end + timedelta(seconds=tail_s)
    while t <= stop:
        batch = []
        while i < n and parse_ts(sim.records[i]["received_ts"]) <= t:
            batch.append(sim.records[i])
            i += 1
        if batch:
            for _ in range(2 if reload_twice else 1):
                ins, dup = repo.load(batch, t, run_id)
                res.loaded += ins
                res.duplicates += dup
        if t <= sim.end:
            for eq in sim.equipment:
                r = svc.path_result(run_id, eq, t)
                if r is None:
                    continue
                d = r.diagnosis
                res.timeline.append(Step(t, eq, d.hop_id, d.state))
                if on_step:
                    on_step(t, eq, d)
                rows = rec.observe(t, eq, d, {h.hop_id: h.label for h in r.hops})
                if rows:
                    repo.insert_alerts(run_id, rows)
                    res.alerts.extend(rows)
                    for row in rows:
                        echo(f"[알람 {iso(t)}] {row['equipment_id']} {row['hop_id']} {row['from_state']}→{row['to_state']} "
                             f"— {row['message']}")
        t += timedelta(seconds=step_s)
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fmc-data-loader", description="시뮬레이터 출력 → Bronze 적재 → 판정 → 상태 전이 알람")
    p.add_argument("--sim-out", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--reset", action="store_true", help="같은 run_id의 이전 행을 지우고 시작(시험용)")
    p.add_argument("--reload-twice", action="store_true", help="같은 묶음을 두 번 넣어 멱등 확인")
    p.add_argument("--quiet", action="store_true")
    a = p.parse_args(argv)
    s = load_settings()
    repo = PgRepo(s.pg_dsn, s.pg_connect_timeout_s)
    sim = SimRun.read(a.sim_out)
    if a.reset:
        repo.reset_run(a.run_id)
    svc = FmcData(repo, s, clock=lambda _rid: datetime.now(timezone.utc))
    res = run(sim, repo, svc, a.run_id, s.step_s, reload_twice=a.reload_twice,
              echo=(lambda *_: None) if a.quiet else print)
    print(f"적재 {res.loaded}건 · 중복 무시 {res.duplicates}건 · 거부 {sim.rejected}건 · 알람 {len(res.alerts)}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
