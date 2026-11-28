"""fmc-load Job 진입점 — Bronze 멱등 적재를 같은 입력으로 여러 번 재생한다 (W1-P4-01 추가 모듈).

출처(J-6): 이 파일만 이 복사본에서 새로 썼다. 적재·DDL은 원본 `산출물/services/fmc-tracer`의 db.py(ensure_schema·load)를,
입력 읽기는 replay.py(SimRun.read)를 그대로 부른다.

원본 `fmc-tracer` 명령(replay.run)과 다른 점
    · replay.run 은 시작할 때 같은 run_id 의 이전 행을 지운다(reset_run, 시험 재실행용).
      이 Job 은 지우지 않는다 — Bronze 는 추가만 한다(db.py 원칙). 그래서 2회째 재생은 전부 '중복 무시'가 되어야 한다(FMC-F007-AC2).
    · 판정·알림(ops.alert)은 하지 않는다. 적재만 한다(판정은 fmc-data·W1-P4-02).

    python -m fmc_tracer.load_job --sim-out /work/sim --run-id fmc-load --passes 2

접속: 환경변수 FMC_PG_DSN(비밀번호 없는 DSN) + PGPASSWORD(K8s Secret → 환경변수, libpq 가 읽는다 — R-3).
종료 코드: 0 = 2회째부터 새로 들어간 행 0 이고 collect_id 중복 0, 1 = 그 밖.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta

from . import db
from .replay import SimRun, parse_ts

DUP_SQL = {
    # 2026-11-28(W2-P4-01): run_id로 좁히지 않으면 같은 DB를 여러 run_id가 공유할 때(이 DAG가 그렇다) 다른 run_id의
    # collect_id가 우연히 같아 보여 오탐 FAIL이 난다. 기본 키가 (run_id, collect_id)이므로 이 run_id 안에서만 세야 맞다.
    "trace": "SELECT count(*) FROM (SELECT collect_id FROM bronze.trace WHERE run_id = %s GROUP BY 1 HAVING count(*) > 1) t",
    "heartbeat": "SELECT count(*) FROM (SELECT collect_id FROM bronze.heartbeat WHERE run_id = %s GROUP BY 1 HAVING count(*) > 1) t",
}


def replay_once(sim: SimRun, conn, run_id: str, step_s: float) -> tuple[int, int]:
    """수신 시각 순서로 step_s 주기 묶음을 넣는다. (새로 들어간 건수, 중복이라 무시한 건수)."""
    ins = dup = 0
    i, n = 0, len(sim.records)
    t = sim.start + timedelta(seconds=step_s)
    while i < n:
        batch = []
        while i < n and parse_ts(sim.records[i]["received_ts"]) <= t:
            batch.append(sim.records[i])
            i += 1
        if batch:
            a, b = db.load(conn, batch, t, run_id)  # 적재 시각 = 이 주기의 시뮬레이션 시각(replay.run 과 같음)
            ins += a
            dup += b
        t += timedelta(seconds=step_s)
    return ins, dup


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fmc-load", description="Bronze 멱등 적재 — 같은 입력을 여러 번 재생")
    p.add_argument("--sim-out", required=True, help="fmc-sim 출력 폴더(계약 검사를 통과한 것)")
    p.add_argument("--run-id", default="fmc-load")
    p.add_argument("--passes", type=int, default=2)
    p.add_argument("--step", type=float, default=5.0)
    a = p.parse_args(argv)

    sim = SimRun.read(a.sim_out)
    passes = []
    with db.connect() as conn:
        db.ensure_schema(conn)  # V1__init.sql 과 같은 DDL(IF NOT EXISTS) — 이미 있으면 바뀌지 않는다
        for k in range(1, a.passes + 1):
            ins, dup = replay_once(sim, conn, a.run_id, a.step)
            passes.append({"pass": k, "records": len(sim.records), "inserted": ins, "duplicates_ignored": dup})
            print(f"재생 {k}회: 입력 {len(sim.records)}건 · 새로 적재 {ins}건 · 중복 무시 {dup}건", flush=True)
        with conn.cursor() as cur:
            counts = {}
            for t in ("trace", "heartbeat"):
                cur.execute(f"SELECT count(*) FROM bronze.{t} WHERE run_id = %s", (a.run_id,))
                counts[t] = cur.fetchone()[0]
            dups = {}
            for t, sql in DUP_SQL.items():
                cur.execute(sql, (a.run_id,))
                dups[t] = cur.fetchone()[0]
    ok = all(x["inserted"] == 0 for x in passes[1:]) and not any(dups.values()) and counts["trace"] > 0
    summary = {"run_id": a.run_id, "passes": passes, "bronze_rows": counts,
               "duplicate_collect_id": dups, "result": "PASS" if ok else "FAIL"}
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
