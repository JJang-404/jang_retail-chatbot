"""시뮬레이터 출력을 시간 순서대로 흘려 보내며 적재 → 판정 → 진단 → 알림 → 상태 파일을 반복한다.

한 주기(step_s, 기본 5초 = 적재기 주기)마다:
    1. 수신 시각(received_ts)이 지금까지인 레코드를 Bronze에 넣는다(멱등). 적재 시각 = 이 주기의 시각.
    2. DB에서 구간별 마지막 수신 시각을 다시 읽는다(설비·통신·수집기 = heartbeat, BRONZE = trace 적재 시각).
    3. 규칙으로 구간 상태를 정하고(되튐 방지 포함) 설비별로 끊긴 구간을 진단한다.
    4. 진단이 바뀌면 알림을 남긴다(ops.alert + 화면 출력).
    5. 수집 경로 지도가 읽는 status.json을 쓴다.

시뮬레이션 시각으로 돌기 때문에 몇 분 분량을 몇 초에 재생할 수 있다(--speed로 실제 시간 비율 지정 가능).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db
from .judge import OK, PENDING, HopState, PathSpec, Rules, diagnose, raw_state

BRONZE = "BRONZE"
LABELS_BY_KIND = {"equipment": "설비", "link": "통신", "collector": "수집기", "stage": "Bronze 적재"}


def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class SimRun:
    out_dir: Path
    manifest: dict
    records: list[dict]  # 수신 시각 순
    specs: list[PathSpec]
    start: datetime
    end: datetime

    @classmethod
    def read(cls, out_dir: str | Path) -> "SimRun":
        out = Path(out_dir)
        man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        recs: list[dict] = []
        for name in ("trace.jsonl", "heartbeat.jsonl"):
            with (out / name).open(encoding="utf-8") as f:
                recs.extend(json.loads(line) for line in f if line.strip())
        recs.sort(key=lambda r: (r["received_ts"], r["collect_id"]))
        topo = man["topology"]
        col = topo["collector_id"]
        specs = []
        for e in topo["equipment"]:
            path = list(e["path"]) + [BRONZE]
            kinds = {path[0]: "equipment", path[1]: "link", col: "collector", BRONZE: "stage"}
            specs.append(PathSpec(e["id"], path, col, {h: LABELS_BY_KIND[k] for h, k in kinds.items()}))
        return cls(out, man, recs, specs, parse_ts(man["sim_start_ts"]), parse_ts(man["sim_end_ts"]))


@dataclass
class StepRecord:
    t: datetime
    equipment_id: str
    hop_id: str | None
    state: str
    hop_states: dict[str, str]


@dataclass
class ReplayResult:
    run_id: str
    timeline: list[StepRecord] = field(default_factory=list)
    alerts: list[dict] = field(default_factory=list)
    loaded: int = 0
    duplicates: int = 0


def run(sim: SimRun, conn, run_id: str, rules: Rules = Rules(), step_s: float = 5.0,
        tail_s: float = 60.0, status_path: Path | None = None, speed: float = 0.0,
        echo=print, reload_twice: bool = False) -> ReplayResult:
    """재생 한 번. reload_twice=True면 각 주기 묶음을 두 번 넣어 멱등(중복 0 증가)을 함께 시험한다."""
    db.ensure_schema(conn)
    db.reset_run(conn, run_id)
    res = ReplayResult(run_id)
    hop_state: dict[tuple[str, str], HopState] = {}
    prev_raw: dict[tuple[str, str], str] = {}
    resumed: dict[tuple[str, str], datetime] = {}
    last_diag: dict[str, tuple[str | None, str]] = {s.equipment_id: (None, OK) for s in sim.specs}
    i, n = 0, len(sim.records)
    t = sim.start + timedelta(seconds=step_s)
    stop = sim.end + timedelta(seconds=tail_s)
    while t <= stop:
        batch = []
        while i < n and parse_ts(sim.records[i]["received_ts"]) <= t:
            batch.append(sim.records[i])
            i += 1
        if batch:
            ins, dup = db.load(conn, batch, t, run_id)
            res.loaded += ins
            res.duplicates += dup
            if reload_twice:
                ins2, dup2 = db.load(conn, batch, t, run_id)
                res.loaded += ins2
                res.duplicates += dup2
        hb, bronze = db.last_seen(conn, run_id)
        judging = t <= sim.end  # 시뮬레이션이 끝난 뒤의 침묵은 장애가 아니다 — 늦게 온 레코드만 마저 적재
        status_hb = []
        for spec in sim.specs:
            ci = spec.path.index(spec.collector_id)
            last, exp = {}, {}
            for hop in spec.path:
                if hop == BRONZE:
                    last[hop], exp[hop] = bronze.get(spec.equipment_id), step_s
                else:
                    last[hop], exp[hop] = hb.get((spec.equipment_id, hop), (None, None))
            # 보정 ②: 수집기까지 구간은 "관측점 쪽 구간이 다시 살아난 시각"보다 앞선 침묵을 세지 않는다
            eff = dict(last)
            for k, hop in enumerate(spec.path[:ci]):
                resumes = [resumed[(spec.equipment_id, y)] for y in spec.path[k + 1 : ci + 1]
                           if (spec.equipment_id, y) in resumed]
                if eff[hop] and resumes:
                    eff[hop] = max(eff[hop], max(resumes))
            states = {}
            for hop in spec.path:
                gap = (t - eff[hop]).total_seconds() if eff[hop] else None
                raw = raw_state(gap, exp[hop], rules) if exp[hop] else "unknown"
                key = (spec.equipment_id, hop)
                if prev_raw.get(key) in ("delayed", "down") and raw == "ok":
                    resumed[key] = last[hop]  # 다시 소식이 온 시각
                    if hop in spec.path[: ci + 1]:
                        # 앞 구간과 수집기 뒤 단계의 그동안 침묵은 이 구간 탓이었다 — 되튐 방지 이력을 지워 바로 다시 판정한다
                        for h in spec.path[: spec.path.index(hop)] + spec.path[ci + 1 :]:
                            hop_state[(spec.equipment_id, h)] = HopState()
                prev_raw[key] = raw
                st = hop_state.setdefault(key, HopState()).update(raw, rules)
                states[hop] = st
                status_hb.append({"equipment_id": spec.equipment_id, "hop_id": hop,
                                  "expected_interval_s": exp[hop], "last_seen": iso(eff[hop]) if eff[hop] else None,
                                  "state": st})
            if not judging:
                continue
            d = diagnose(spec, states, eff, exp, t, rules)
            res.timeline.append(StepRecord(t, spec.equipment_id, d.hop_id, d.state, dict(states)))
            if d.state == PENDING:
                continue  # 확인 중 — 알림을 미룬다
            prev = last_diag[spec.equipment_id]
            if (d.hop_id, d.state) != prev:
                frm = f"{prev[0]}:{prev[1]}" if prev[0] else OK
                msg = d.message if d.hop_id else f"{spec.equipment_id}: 정상으로 돌아옴"
                db.add_alert(conn, run_id, t, spec.equipment_id, d.hop_id, frm, d.state, msg)
                res.alerts.append({"at": iso(t), "equipment_id": spec.equipment_id, "hop_id": d.hop_id,
                                   "from": frm, "to": d.state, "message": msg})
                echo(f"[알림 {iso(t)}] {msg}")
                last_diag[spec.equipment_id] = (d.hop_id, d.state)
        if status_path:
            status = {"as_of": iso(t),
                      "rules": {"delayed_if_gap_over_expected_x": rules.delayed_x,
                                "down_if_gap_over_expected_x": rules.down_x,
                                "note": "가정값 — 기준선을 잰 뒤 조정"},
                      "heartbeats": [h for h in status_hb if h["last_seen"]],
                      "diagnosis": [{"equipment_id": r.equipment_id, "hop_id": r.hop_id, "state": r.state}
                                    for r in res.timeline[-len(sim.specs):]] if judging else [],
                      "source": f"fmc-tracer run_id={run_id}"}
            tmp = status_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(status_path)  # 화면이 반쯤 쓴 파일을 읽지 않게 바꿔 끼운다
        if speed > 0:
            time.sleep(step_s / speed)
        t += timedelta(seconds=step_s)
    return res


def map_metadata(sim: SimRun, rules: Rules = Rules(), step_s: float = 5.0) -> dict:
    """수집 경로 지도(D안 시제품) 빌드 입력 — 시뮬레이터 토폴로지 그대로(경로 끝 = BRONZE).

    지도 빌드: npm run build -- <이 파일>. 처음 상태는 시뮬레이션 시작 시각에 모든 구간 정상으로 둔다.
    """
    topo = sim.manifest["topology"]
    hops, seen = [], set()

    def add(hid, kind, label):
        if hid not in seen:
            seen.add(hid)
            hops.append({"id": hid, "kind": kind, "label": label})

    for e in topo["equipment"]:
        eq, link = e["path"][0], e["path"][1]
        proto = e["protocol"].split("(")[1].split(")")[0] if "(" in e["protocol"] else e["protocol"]
        add(eq, "equipment", f"{eq} 설비")
        add(link, "link", f"통신({proto})")
    add(topo["collector_id"], "collector", "수집기")
    add(BRONZE, "stage", "Bronze 원본 보존")
    intervals = {r["hop_id"]: r["expected_interval_s"] for r in sim.records if r["record_type"] != "trace"}
    t0 = iso(sim.start)
    return {
        "schema_version": "0.1",
        "note": "fmc-tracer가 시뮬레이터 manifest에서 만든 가상 구성. 실제 장비·회사 정보가 아니다.",
        "topology": {
            "site": {"id": "FAB-SIM", "name": "가상 공장"},
            "lines": [{"id": "L1", "name": "라인 1"}],
            "equipment": [{"id": e["id"], "name": f"{e['id']} 설비", "line_id": "L1", "chambers": e["chambers"],
                           "protocol": e["protocol"], "sampling_ms": e["sampling_ms"],
                           "context_keys": e["context_keys"], "path": list(e["path"]) + [BRONZE]}
                          for e in topo["equipment"]],
            "hops": hops,
        },
        "status": {
            "as_of": t0,
            "rules": {"delayed_if_gap_over_expected_x": rules.delayed_x, "down_if_gap_over_expected_x": rules.down_x,
                      "note": "가정값 — 기준선을 잰 뒤 조정"},
            "heartbeats": [{"equipment_id": s.equipment_id, "hop_id": h,
                            "expected_interval_s": step_s if h == BRONZE else intervals.get(h, step_s),
                            "last_seen": t0, "state": "ok"} for s in sim.specs for h in s.path],
            "source": "fmc-tracer 초기값(시뮬레이션 시작)",
        },
    }
