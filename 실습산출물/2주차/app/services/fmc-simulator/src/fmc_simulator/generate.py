"""가상 설비 데이터 생성 — 계약(contract/schema.yaml) v0.2 형식의 trace·heartbeat·event 레코드.

순서(이 순서라 이상을 넣어도 정상 부분의 값·시각은 바뀌지 않는다 — 기준 실행과 비교 가능):
  1. 정상 실행을 만든다(값 잡음·지연 난수는 이상과 무관하게 같은 순서로 소비).
  2. 이상을 적용한다: 값 이상(drift·step_shift·gain_decay·mfc_drift) → outage(레코드 제거) → delay(수신 시각 늦춤).
  3. 수신 시각 순으로 정렬하고 수집기 일련번호·수집 건 ID를 붙인다(설비마다 trace·heartbeat·event가 한 번호 줄).

시계: 수집기 시계를 '참 시각'으로 둔다. 설비 시계 = 참 시각 + clock_skew_ms.

챔버 상태(v0.2): (설비, 챔버)마다 '마지막 세정 뒤 처리한 웨이퍼 수'(wafers_since_clean)를 센다. Lot이 바뀌어도 이어지고,
chamber_cycle.clean_every_wafers에 닿으면 그 챔버만 세정 레시피(NF3_CLEAN → PRECOAT)를 돌린 뒤 0으로 돌아간다.
per_wafer_delta(챔버 누적 드리프트)는 이 수에 곱한다 — 수업: 막이 쌓이며 값이 오르고 Clean+Precoat에서 돌아온다(23일 11시 B-10 p.59).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .contract import (
    contract_version,
    make_collect_id,
    ms_to_ts,
    producer_fields,
    ts_to_ms,
)

GENERATOR_NAME = "fmc-simulator"

# 레코드가 지나는 구간 종류. outage·delay는 이 목록에 그 구간이 있는 레코드에만 걸린다.
PASSES = {
    "trace": ("equipment", "link", "collector"),
    "equipment_alive": ("equipment", "link", "collector"),
    "linktest": ("link", "collector"),
    "collector_alive": ("collector",),
    "event": ("equipment", "link", "collector"),
}
HB_HOP_KIND = {"equipment_alive": "equipment", "linktest": "link", "collector_alive": "collector"}
KIND_ORDER = {"trace": 0, "equipment_alive": 1, "linktest": 2, "collector_alive": 3, "event": 4}
HOP_KIND_KO = {"equipment": "설비", "link": "통신", "collector": "수집기"}
VALUE_TYPES = ("drift", "step_shift", "gain_decay", "mfc_drift")
CATEGORY = {"outage": "path", "delay": "path", "drift": "process", "step_shift": "process",
            "mfc_drift": "process", "gain_decay": "sensor"}


def config_sha256(config: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass
class Raw:
    """정렬·번호 붙이기 전 내부 레코드."""

    kind: str  # trace | equipment_alive | linktest | collector_alive | event
    equipment_id: str
    true_ms: int
    event_ms: int
    sent_ms: int
    recv_ms: int
    fields: dict[str, Any] = field(default_factory=dict)
    base_recv_ms: int = 0  # 이상 적용 전 수신 시각(outage·delay 창 판정용)
    step_sp: float | None = None  # trace: 그 단계 설정값(per_wafer_delta 제외) — mfc_drift용
    order: int = 0  # 같은 시각 이벤트의 생성 순서(정렬 동점 처리)


@dataclass
class SimResult:
    trace: list[dict[str, Any]]
    heartbeat: list[dict[str, Any]]
    anomalies: list[dict[str, Any]]
    topology: dict[str, Any]
    sim_start_ms: int
    sim_end_ms: int
    config: dict[str, Any]
    config_sha256: str
    event: list[dict[str, Any]] = field(default_factory=list)

    def rows(self, record_type: str) -> list[dict[str, Any]]:
        return {"trace": self.trace, "heartbeat": self.heartbeat, "event": self.event}[record_type]


# ---------------------------------------------------------------- 정상 실행
def _rng(seed: int, *parts: str) -> random.Random:
    # str 시드는 sha512로 바뀌어 PYTHONHASHSEED와 무관하게 재현된다.
    return random.Random("|".join([str(seed), *parts]))


def _step_base(sensor: dict[str, Any], step_id: str, frac: float) -> float:
    """단계 설정값(챔버 누적 드리프트 제외). profile이 있으면 단계 안 경과 비율(frac, 0~1)에 따라 바뀐다.

    profile {start, end, endpoint_frac}: start에서 출발해 endpoint_frac 시점에 end에 닿고(가속), 그 뒤 평탄 —
    NF3 세정의 종말점(EPD) 모양. 평탄해지기 시작하는 곳이 종말점이다.
    """
    prof = sensor.get("profile", {}).get(step_id)
    if prof:
        a, b, ep = float(prof["start"]), float(prof["end"]), float(prof["endpoint_frac"])
        return b if frac >= ep else a + (b - a) * (frac / ep) ** 2
    sp = sensor["setpoint"]
    return float(sp.get(step_id, sp["default"]))


def _setpoint(sensor: dict[str, Any], step_id: str, wafers_since_clean: int | None, frac: float = 0.0) -> float:
    """설정값 = 단계 값 + per_wafer_delta × (이 챔버가 마지막 세정 뒤 처리한 웨이퍼 수).

    v0.1은 Lot 안 자리 번호(slot_no − 1)를 곱해서 Lot마다 0으로 돌아가고 두 챔버가 같은 값을 썼다(버그) — v0.2에서 고침.
    """
    delta = float(sensor.get("per_wafer_delta", {}).get(step_id, 0.0))
    return _step_base(sensor, step_id, frac) + delta * (wafers_since_clean or 0)


def _equipment_raws(cfg: dict[str, Any], eq: dict[str, Any], start_ms: int) -> tuple[list[Raw], list[Raw], int]:
    """설비 한 대의 trace·event. 반환: (trace, event, 끝 시각 ms)."""
    seed = cfg["seed"]
    val_rng = _rng(seed, eq["id"], "value")
    lat_rng = _rng(seed, eq["id"], "latency")
    ev_rng = _rng(seed, eq["id"], "event")
    buf_lo, buf_hi = cfg["latency_ms"]["send_buffer"]
    lnk_lo, lnk_hi = cfg["latency_ms"]["link"]
    sampling = int(eq["sampling_ms"])
    skew = int(eq["clock_skew_ms"])
    ceids = cfg.get("ceid", {})
    cycle = cfg.get("chamber_cycle")  # 없으면 세정 없음(v0.1 설정과 같은 동작)
    clean_every = int(cycle["clean_every_wafers"]) if cycle else None
    init = eq.get("initial_wafers_since_clean", {})
    wsc = {ch: int(init.get(ch, 0)) for ch in eq["chambers"]}  # (설비, 챔버)마다 — Lot이 바뀌어도 이어짐
    smpl: dict[tuple[str, Any], int] = {}  # (챔버, trace_id) → 마지막 표본 번호
    traces: list[Raw] = []
    events: list[Raw] = []
    t = start_ms

    def emit_event(kind: str, at_ms: int, chamber: str | None, ctx: dict[str, Any], w: int | None) -> None:
        buf = ev_rng.randint(buf_lo, buf_hi)
        lat = ev_rng.randint(lnk_lo, lnk_hi)
        events.append(Raw(
            kind="event", equipment_id=eq["id"], true_ms=at_ms,
            event_ms=at_ms + skew, sent_ms=at_ms + skew + buf, recv_ms=at_ms + buf + lat, order=len(events),
            fields={
                "link_id": eq["link_id"], "chamber_id": chamber, "event_kind": kind,
                "ceid": int(ceids[kind]) if kind in ceids else None,
                "lot_id": ctx["lot_id"], "wafer_id": ctx["wafer_id"], "slot_no": ctx["slot_no"],
                "recipe_id": ctx["recipe_id"], "wafers_since_clean": w,
            },
        ))

    def run_recipe(recipe_id: str, chamber: str, ctx: dict[str, Any], w: int | None) -> None:
        nonlocal t
        rec = cfg["recipes"][recipe_id]
        svids = rec.get("svids")
        sensors = [s for s in cfg["sensors"] if svids is None or int(s["svid"]) in svids]
        trid = rec.get("trace_id")
        for step_no, step in enumerate(rec["steps"], start=1):
            n = int(step["duration_s"]) * 1000 // sampling
            ev = step.get("event")
            if ev:
                emit_event(f"{ev}_START", t, chamber, ctx, None)
            for i in range(n):
                key = (chamber, trid)
                smpl[key] = smpl.get(key, 0) + 1
                for s in sensors:
                    base = _step_base(s, step["step_id"], i / n)
                    v = _setpoint(s, step["step_id"], w, i / n) + val_rng.gauss(0.0, float(s["noise_sd"]))
                    if "min" in s:
                        v = max(float(s["min"]), v)
                    buf = lat_rng.randint(buf_lo, buf_hi)
                    lat = lat_rng.randint(lnk_lo, lnk_hi)
                    traces.append(Raw(
                        kind="trace", equipment_id=eq["id"], true_ms=t,
                        event_ms=t + skew, sent_ms=t + skew + buf, recv_ms=t + buf + lat, step_sp=base,
                        fields={
                            "link_id": eq["link_id"], "chamber_id": chamber,
                            "svid": int(s["svid"]), "sensor_name": s["name"], "value": v, "unit": s["unit"],
                            "lot_id": ctx["lot_id"], "wafer_id": ctx["wafer_id"], "slot_no": ctx["slot_no"],
                            "recipe_id": recipe_id, "step_id": step["step_id"], "step_no": step_no,
                            "wafers_since_clean": w, "layer_no": None,
                            "trace_id": trid, "sample_no": smpl[key],
                        },
                    ))
                t += sampling
            if ev:
                emit_event(f"{ev}_END", t, chamber, ctx, None)

    def run_clean(chamber: str) -> None:
        clean_rid = cycle["clean_recipe"]
        ctx = {"lot_id": None, "wafer_id": None, "slot_no": None, "recipe_id": clean_rid}
        first = len(events)
        run_recipe(clean_rid, chamber, ctx, None)
        for e in events[first:]:  # 세정 시작 이벤트에 '세정 직전까지 센 수'를 남긴다
            if e.fields["event_kind"] == "CLEAN_START":
                e.fields["wafers_since_clean"] = wsc[chamber]
                break
        wsc[chamber] = 0

    wpl = int(eq["wafers_per_lot"])
    for lot_no in range(1, int(eq["lots"]) + 1):
        lot_id = f"LOT-{eq['id'].replace('EQP-', '')}-{lot_no:04d}"  # 시뮬레이터 규칙(가정)
        lot_ctx = {"lot_id": lot_id, "wafer_id": None, "slot_no": None, "recipe_id": eq["recipe_id"]}
        emit_event("LOT_START", t, None, lot_ctx, None)
        for slot in range(1, wpl + 1):
            t += int(eq["transfer_s"]) * 1000
            chamber = eq["chambers"][(slot - 1) % len(eq["chambers"])]
            ctx = {"lot_id": lot_id, "wafer_id": f"{lot_id}-W{slot:02d}", "slot_no": slot, "recipe_id": eq["recipe_id"]}
            w = wsc[chamber]
            emit_event("WAFER_START", t, chamber, ctx, w)
            run_recipe(eq["recipe_id"], chamber, ctx, w)
            emit_event("WAFER_END", t, chamber, ctx, w)
            wsc[chamber] += 1
            if slot == wpl:
                emit_event("LOT_END", t, None, lot_ctx, None)
            if clean_every is not None and wsc[chamber] >= clean_every:
                run_clean(chamber)  # 그 챔버만. 다른 챔버의 수는 그대로
    return traces, events, t


def _heartbeat_raws(cfg: dict[str, Any], eq: dict[str, Any], start_ms: int, end_ms: int) -> list[Raw]:
    seed = cfg["seed"]
    rng = _rng(seed, eq["id"], "heartbeat")
    buf_lo, buf_hi = cfg["latency_ms"]["send_buffer"]
    lnk_lo, lnk_hi = cfg["latency_ms"]["link"]
    skew = int(eq["clock_skew_ms"])
    hop_ids = {"equipment": eq["id"], "link": eq["link_id"], "collector": cfg["collector_id"]}
    out: list[Raw] = []
    for hb_kind, interval_s in cfg["heartbeat_interval_s"].items():
        step = int(float(interval_s) * 1000)
        t = start_ms
        while t < end_ms:
            buf = rng.randint(buf_lo, buf_hi)
            lat = rng.randint(lnk_lo, lnk_hi)
            if hb_kind == "equipment_alive":  # 설비 시계, 통신 구간을 거쳐 옴
                ev, se, rc = t + skew, t + skew + buf, t + buf + lat
            elif hb_kind == "linktest":  # 수집기 시계, 왕복
                ev, se, rc = t, t, t + 2 * lat
            else:  # collector_alive — 수집기 자기 신호
                ev, se, rc = t, t, t
            hop_kind = HB_HOP_KIND[hb_kind]
            out.append(Raw(
                kind=hb_kind, equipment_id=eq["id"], true_ms=t, event_ms=ev, sent_ms=se, recv_ms=rc,
                fields={
                    "hop_id": hop_ids[hop_kind], "hop_kind": hop_kind, "hb_kind": hb_kind,
                    "expected_interval_s": interval_s,
                },
            ))
            t += step
    return out


# ---------------------------------------------------------------- 이상 주입
def _hop_kind(cfg: dict[str, Any], equipment_id: str, hop_id: str) -> str:
    eq = next(e for e in cfg["equipment"] if e["id"] == equipment_id)
    kinds = {eq["id"]: "equipment", eq["link_id"]: "link", cfg["collector_id"]: "collector"}
    if hop_id not in kinds:
        raise ValueError(f"{equipment_id}의 경로에 없는 구간: {hop_id}")
    return kinds[hop_id]


def _sensor(cfg: dict[str, Any], svid: int) -> dict[str, Any]:
    return next(x for x in cfg["sensors"] if x["svid"] == svid)


def _value_anomaly(cfg: dict[str, Any], a: dict[str, Any], raws: list[Raw], s: int, e: int
                   ) -> tuple[list[Raw], dict[str, Any], int, int]:
    """값 이상 하나를 적용한다. 반환: (바꾼 행, 정답표 조각, 창 시작 ms, 창 끝 ms). 창은 event_ts(설비 시계) 기준."""
    eq_id, svid = a["equipment_id"], a["svid"]
    sensor = _sensor(cfg, svid)
    name, unit = sensor["name"], sensor["unit"]
    mine = [r for r in raws if r.kind == "trace" and r.equipment_id == eq_id and r.fields["svid"] == svid]
    rec: dict[str, Any] = {"svid": svid, "time_basis": "event_ts"}
    t = a["type"]
    if t == "drift":
        slope = float(a["slope_per_s"])
        hit = [r for r in mine if s <= r.event_ms < e]
        for r in hit:
            r.fields["value"] += slope * (r.event_ms - s) / 1000.0
        rec.update(params={"slope_per_s": slope, "unit": unit},
                   effects={"offset_at_end": round(slope * a["duration_s"], 4)})
        rec["expected_diagnosis"] = (
            f"{eq_id} {name}(SVID {svid}) 값이 {ms_to_ts(s)}부터 "
            f"초당 {slope:+g} {unit}씩 점진 변화(드리프트) — 수집 경로는 정상")
    elif t == "step_shift":
        steps = a.get("step_ids")
        hit = [r for r in mine if r.fields["wafer_id"] == a["wafer_id"] and (not steps or r.fields["step_id"] in steps)]
        if not hit:
            raise ValueError(f"{a['anomaly_id']}: {eq_id}에 {a['wafer_id']}의 SVID {svid} 행이 없다")
        off = float(a["offset"])
        for r in hit:
            r.fields["value"] += off
        s = min(r.event_ms for r in hit)
        e = max(r.event_ms for r in hit) + int(next(x for x in cfg["equipment"] if x["id"] == eq_id)["sampling_ms"])
        chamber = hit[0].fields["chamber_id"]
        rec.update(params={"wafer_id": a["wafer_id"], "offset": off, "unit": unit, "step_ids": list(steps or []),
                           "chamber_id": chamber},
                   effects={})
        rec["expected_diagnosis"] = (
            f"{eq_id} {chamber} 웨이퍼 {a['wafer_id']} 한 장에서만 {name}(SVID {svid}) 값이 {off:+g} {unit} 어긋남"
            f"(Wafer Sliding 같은 단발 공정 이상) — 앞뒤 웨이퍼의 추세와 수집 경로는 정상")
    elif t == "gain_decay":
        k = float(a["decay_per_s"])
        hit = [r for r in mine if s <= r.event_ms < e]
        for r in hit:
            r.fields["value"] *= math.exp(-k * (r.event_ms - s) / 1000.0)
        rec.update(params={"decay_per_s": k, "unit": unit},
                   effects={"gain_at_end": round(math.exp(-k * a["duration_s"]), 4)})
        rec["expected_diagnosis"] = (
            f"{eq_id} {name}(SVID {svid}) 측정 이득이 {ms_to_ts(s)}부터 곱으로 줄어듦(창 오염 같은 센서 이상) — "
            f"모든 값이 같은 비율로 작아지고 공정·수집 경로는 정상. 두 파장 비율로 확인, 창 교체로 회복")
    elif t == "mfc_drift":
        pct = float(a["slope_pct_per_s"])
        hit = [r for r in mine if s <= r.event_ms < e and (r.step_sp or 0.0) > 0.0]  # 가스가 흐를 때만
        for r in hit:
            r.fields["value"] += r.step_sp * pct / 100.0 * (r.event_ms - s) / 1000.0
        rec.update(params={"slope_pct_per_s": pct, "unit": unit},
                   effects={"offset_pct_at_end": round(pct * a["duration_s"], 4)})
        rec["expected_diagnosis"] = (
            f"{eq_id} {name}(SVID {svid}) 가스 유량 실측이 {ms_to_ts(s)}부터 설정값에서 초당 {pct:+g}%씩 벗어남"
            f"(MFC 드리프트) — 가스를 흘리는 단계에서만 보이고 수집 경로는 정상")
    else:
        raise ValueError(f"모르는 값 이상 유형: {t}")
    return hit, rec, s, e


def _apply_anomalies(cfg: dict[str, Any], raws: list[Raw], start_ms: int) -> tuple[list[Raw], list[dict[str, Any]]]:
    for r in raws:
        r.base_recv_ms = r.recv_ms
    records: list[dict[str, Any]] = []
    value_hits: dict[str, list[Raw]] = {}
    order = {**{t: 0 for t in VALUE_TYPES}, "outage": 1, "delay": 2}
    for a in sorted(cfg.get("anomalies", []), key=lambda a: (order[a["type"]], a["anomaly_id"])):
        s = start_ms + int(a.get("start_s", 0) * 1000)
        e = s + int(a.get("duration_s", 0) * 1000)
        eq_id = a["equipment_id"]
        rec: dict[str, Any] = {"anomaly_id": a["anomaly_id"], "type": a["type"],
                               "category": CATEGORY[a["type"]], "equipment_id": eq_id}
        if a["type"] in VALUE_TYPES:
            hit, part, s, e = _value_anomaly(cfg, a, raws, s, e)
            rec.update(part)
            value_hits[a["anomaly_id"]] = hit
        else:
            kind = _hop_kind(cfg, eq_id, a["hop_id"])
            hit = [r for r in raws if r.equipment_id == eq_id and kind in PASSES[r.kind]
                   and s <= r.base_recv_ms < e]
            counts: dict[str, int] = {}
            for r in hit:
                counts[r.kind] = counts.get(r.kind, 0) + 1
            rec.update(hop_id=a["hop_id"], time_basis="received_ts")
            if a["type"] == "outage":
                drop = {id(r) for r in hit}
                raws = [r for r in raws if id(r) not in drop]
                rec.update(params={"hop_kind": kind},
                           effects={"dropped_rows": dict(sorted(counts.items())),
                                    "silenced_kinds": [k for k in KIND_ORDER if kind in PASSES[k]]})
                rec["expected_diagnosis"] = (
                    f"{eq_id}의 {a['hop_id']}({HOP_KIND_KO[kind]}) 구간 끊김 의심 — "
                    f"{ms_to_ts(s)}부터 {int(a['duration_s'])}초 동안 이 구간을 지나는 데이터 수신 없음")
            elif a["type"] == "delay":
                if kind == "equipment":
                    raise ValueError("delay는 link·collector 구간에만 넣는다(v0.1)")
                d = int(a["delay_s"] * 1000)
                for r in hit:
                    r.recv_ms += d
                rec.update(params={"hop_kind": kind, "delay_s": a["delay_s"]},
                           effects={"delayed_rows": dict(sorted(counts.items()))})
                rec["expected_diagnosis"] = (
                    f"{eq_id}의 {a['hop_id']}({HOP_KIND_KO[kind]}) 구간 지연 — "
                    f"{ms_to_ts(s)}부터 {int(a['duration_s'])}초 동안 수신이 약 {a['delay_s']}초 늦음(데이터 손실 없음)")
            else:
                raise ValueError(f"모르는 이상 유형: {a['type']}")
        rec["start_ts"], rec["end_ts"] = ms_to_ts(s), ms_to_ts(e)
        records.append(rec)
    # 값 이상의 바뀐 행 수는 끊김으로 빠진 행을 뺀 뒤에 센다(출력에 실제로 남은 행 = 기준 실행과 비교해 다른 행)
    alive = {id(r) for r in raws}
    for rec in records:
        if rec["anomaly_id"] in value_hits:
            rec["effects"] = {"trace_rows_modified": sum(id(r) in alive for r in value_hits[rec["anomaly_id"]]),
                              **rec["effects"]}
    key_order = ["anomaly_id", "type", "category", "equipment_id", "hop_id", "svid", "time_basis",
                 "start_ts", "end_ts", "params", "effects", "expected_diagnosis"]
    records = [{k: r[k] for k in key_order if k in r} for r in sorted(records, key=lambda r: r["anomaly_id"])]
    return raws, records


# ---------------------------------------------------------------- 실행
def simulate(config: dict[str, Any]) -> SimResult:
    cfg = copy.deepcopy(config)
    start_ms = ts_to_ms(cfg["sim_start_ts"])
    sha = config_sha256(cfg)

    traces: list[Raw] = []
    events: list[Raw] = []
    end_ms = start_ms
    for eq in cfg["equipment"]:
        t, ev, eq_end = _equipment_raws(cfg, eq, start_ms)
        traces += t
        events += ev
        end_ms = max(end_ms, eq_end)
    hbs: list[Raw] = []
    for eq in cfg["equipment"]:
        hbs += _heartbeat_raws(cfg, eq, start_ms, end_ms)

    raws, anomalies = _apply_anomalies(cfg, traces + hbs + events, start_ms)

    def sort_key(r: Raw):
        sub = r.fields.get("svid", 0) if r.kind == "trace" else r.order
        return (r.recv_ms, r.equipment_id, KIND_ORDER[r.kind], sub, r.event_ms)

    raws.sort(key=sort_key)
    col = cfg["collector_id"]
    source = {"kind": "simulator", "name": GENERATOR_NAME, "version": __version__,
              "ref": f"seed={cfg['seed']};config={sha[:12]}"}
    fields = {rt: producer_fields(rt) for rt in ("trace", "heartbeat", "event")}
    seq: dict[str, int] = {}
    out: dict[str, list[dict[str, Any]]] = {"trace": [], "heartbeat": [], "event": []}
    ver = contract_version()
    for r in raws:
        seq[r.equipment_id] = seq.get(r.equipment_id, 0) + 1  # 설비마다 한 줄 — trace·heartbeat·event 공통
        n = seq[r.equipment_id]
        rtype = r.kind if r.kind in ("trace", "event") else "heartbeat"
        rec = {
            "schema_version": ver,
            "record_type": rtype,
            "collect_id": make_collect_id(r.equipment_id, col, n),
            "equipment_id": r.equipment_id, "collector_id": col, "collector_seq": n,
            "event_ts": ms_to_ts(r.event_ms), "sent_ts": ms_to_ts(r.sent_ms), "received_ts": ms_to_ts(r.recv_ms),
            "is_simulated": True, "source": dict(source),
            "received_ts_basis": "collector",  # 시뮬레이터의 수신 시각은 늘 수집기 시계
            **r.fields,
        }
        if rtype == "trace":
            rec["value"] = round(rec["value"], 4)
        out[rtype].append({k: rec[k] for k in fields[rtype]})

    cycle = cfg.get("chamber_cycle")
    topology = {"collector_id": col, "equipment": [
        {"id": e["id"], "chambers": list(e["chambers"]), "protocol": e["protocol"],
         "sampling_ms": int(e["sampling_ms"]),
         "context_keys": ["lot_id", "wafer_id", "recipe_id", "step_id", "wafers_since_clean"],
         "path": [e["id"], e["link_id"], col], "clock_skew_ms": int(e["clock_skew_ms"]),
         **({"chamber_cycle": {"clean_every_wafers": int(cycle["clean_every_wafers"]),
                               "clean_recipe_id": cycle["clean_recipe"],
                               "initial_wafers_since_clean": {ch: int(e.get("initial_wafers_since_clean", {}).get(ch, 0))
                                                              for ch in e["chambers"]}}} if cycle else {})}
        for e in cfg["equipment"]]}
    return SimResult(out["trace"], out["heartbeat"], anomalies, topology, start_ms, end_ms, cfg, sha, out["event"])
