"""fmc-live(실시간 모드) 단위 테스트 — DB 없음. W1-P3-06 §3-2.

같은 시드·같은 시작 시각이면 정상 부분 값이 같다(난수를 장비·용도별로 나눔) → 기준 실행과 주입 실행을 비교해
'주입한 이상이 맞는 센서·구간만 바꾸는지'를 본다.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections import Counter, defaultdict

import pytest

from fmc_simulator.contract import producer_fields, record_errors, ts_to_ms
from fmc_simulator.live_engine import (
    PATH_FAULTS,
    SPEC_KINDS,
    VALUE_FAULTS,
    LiveEngine,
    equipment_baselines,
    expected_value,
    load_config,
)
from fmc_simulator.live_main import LiveRunner, serve

T0 = 1_800_000_000_000  # 고정 시작 시각(ms)
P = 15_000  # 웨이퍼 주기
EQS = [f"EQP-0{i}" for i in range(1, 9)]


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def run(cfg, wafers: int, inject: list[tuple[str, str]] | None = None, inject_at_wafer: int = 0,
        clear_at_wafer: int | None = None, clear_eq: str | None = None) -> list[dict]:
    """wafers 주기만큼 돌린다. inject_at_wafer 주기 시점에 주입, clear_at_wafer 시점에 해제."""
    e = LiveEngine(cfg, start_ms=T0)
    out: list[dict] = []
    for k in range(1, wafers + 1):
        if inject and k - 1 == inject_at_wafer:
            for eq, kind in inject:
                e.inject(eq, kind)
        if clear_at_wafer is not None and k - 1 == clear_at_wafer:
            e.clear(clear_eq)
        out += e.advance(T0 + k * P)
    return out


@pytest.fixture(scope="module")
def normal(cfg):
    return run(cfg, 120)


def trace_key(r):
    return (r["equipment_id"], r["svid"], r["event_ts"])


def by_key(rows):
    return {trace_key(r): r for r in rows if r["record_type"] == "trace"}


def active_step(cfg, r) -> bool:
    s = next(x for x in cfg["sensors"] if x["svid"] == r["svid"])
    return r["step_id"] not in (s.get("setpoint") or {})


# ---------------------------------------------------------------- 정상
def test_normal_samples_within_3sigma(cfg, normal):
    """정상 값(기준선 식 단계)의 99% 이상이 장비 기준선 + 기울기 × 세정 후 매수 ±3σ 안."""
    base = equipment_baselines(cfg)
    sens = {s["svid"]: s for s in cfg["sensors"]}
    rows = [r for r in normal if r["record_type"] == "trace" and active_step(cfg, r)]
    inside = sum(abs(r["value"] - expected_value(sens[r["svid"]], base[r["equipment_id"]][r["svid"]],
                                                 r["wafers_since_clean"])) <= 3 * sens[r["svid"]]["sd"] for r in rows)
    assert len(rows) > 50_000
    assert inside / len(rows) >= 0.99, inside / len(rows)


def test_normal_wafer_dep_mean_within_3sigma(cfg, normal):
    """웨이퍼 요약값(DEP 평균)도 99% 이상이 ±3σ 안 — 추세 그래프의 정상 띠."""
    base = equipment_baselines(cfg)
    sens = {s["svid"]: s for s in cfg["sensors"]}
    g = defaultdict(list)
    for r in normal:
        if r["record_type"] == "trace" and r["step_id"] == "DEP":
            g[(r["equipment_id"], r["wafer_id"], r["svid"], r["wafers_since_clean"])].append(r["value"])
    ok = sum(abs(sum(v) / len(v) - expected_value(sens[s], base[eq][s], w)) <= 3 * sens[s]["sd"]
             for (eq, _, s, w), v in g.items())
    assert ok / len(g) >= 0.99


def test_eight_equipment_one_wafer_per_15s(normal):
    wafers = Counter()
    for r in normal:
        if r["record_type"] == "trace":
            wafers[(r["equipment_id"], r["wafer_id"])] += 1
    per_eq = Counter(eq for eq, _ in wafers)
    assert sorted(per_eq) == EQS
    assert all(119 <= n <= 120 for n in per_eq.values()), per_eq  # 마지막 웨이퍼는 수신 중일 수 있음
    assert set(wafers.values()) <= {98} | set(range(1, 98))


def test_eleven_sensors_and_sampling_rates(cfg, normal):
    rows = [r for r in normal if r["record_type"] == "trace" and r["equipment_id"] == "EQP-01"]
    first = rows[0]["wafer_id"]
    per = Counter(r["svid"] for r in rows if r["wafer_id"] == first)
    assert len(per) == 11
    hz = {s["svid"]: s["sampling_hz"] for s in cfg["sensors"]}
    assert all(per[s] == {1.0: 12, 0.5: 7, 0.2: 5}[hz[s]] for s in per), per


def test_clean_cycle_resets_since(normal):
    ws = [r["wafers_since_clean"] for r in normal if r["record_type"] == "trace" and r["equipment_id"] == "EQP-01"
          and r["svid"] == 1001 and r["step_id"] == "DEP"]
    assert max(ws) == 24 and min(ws) == 0
    # 0,1,…,24,0,… 로만 바뀐다
    seq = [w for i, w in enumerate(ws) if i == 0 or w != ws[i - 1]]
    assert all(b == (a + 1) % 25 for a, b in zip(seq, seq[1:]))


def test_heartbeats_all_hops(normal):
    hb = Counter((r["equipment_id"], r["hop_id"], r["hb_kind"]) for r in normal if r["record_type"] == "heartbeat")
    for i, eq in enumerate(EQS, start=1):
        col = "COL-01" if i <= 4 else "COL-02"
        assert hb[(eq, eq, "equipment_alive")] >= 355  # 30분 / 5초
        assert hb[(eq, f"LINK-0{i}", "linktest")] >= 178
        assert hb[(eq, col, "collector_alive")] >= 359


# ---------------------------------------------------------------- 계약
def test_records_validate_against_contract(normal):
    sample = normal[:4000] + normal[-4000:]
    errs = [e for r in sample for e in record_errors(r)]
    assert errs == []
    for r in sample:
        assert list(r) == producer_fields(r["record_type"])
        assert r["is_simulated"] is True


def test_collect_id_unique_and_seq_gapless(normal):
    ids = [r["collect_id"] for r in normal]
    assert len(ids) == len(set(ids))
    seq = defaultdict(list)
    for r in normal:
        seq[r["equipment_id"]].append(r["collector_seq"])
    for eq, s in seq.items():
        assert s == list(range(1, len(s) + 1)), eq


def test_resume_seq_continues(cfg):
    e = LiveEngine(cfg, start_ms=T0, initial_seq={"EQP-03": 500})
    recs = e.advance(T0 + 2 * P)
    assert min(r["collector_seq"] for r in recs if r["equipment_id"] == "EQP-03") == 501


def test_deterministic(cfg):
    a = run(cfg, 5)
    b = run(cfg, 5)
    assert json.dumps(a) == json.dumps(b)


# ---------------------------------------------------------------- 값 이상
EXPECT = {  # 종류 → (바뀌는 센서, 방향 {svid: +1/-1})
    "A05": {1001: -1, 1012: -1, 1006: +1},
    "A06": {9701: -1},
    "A07": {2001: +1},
    "A08": {1004: +1, 1010: -1},
}


@pytest.mark.parametrize("kind", list(EXPECT))
def test_value_injection_changes_right_sensor(cfg, normal, kind):
    eq = "EQP-04"
    inj = run(cfg, 40, inject=[(eq, kind)], inject_at_wafer=20)
    base = by_key(normal)
    changed: dict[int, list[float]] = defaultdict(list)
    for k, r in by_key(inj).items():
        b = base[k]
        if r["value"] != b["value"]:
            assert r["equipment_id"] == eq  # 다른 장비는 그대로
            changed[r["svid"]].append(r["value"] - b["value"])
    assert set(changed) == set(EXPECT[kind]), changed.keys()
    for svid, sign in EXPECT[kind].items():
        assert all(d * sign > 0 for d in changed[svid]), (svid, changed[svid][:3])


def test_a05_sliding_is_single_wafer(cfg):
    inj = run(cfg, 40, inject=[("EQP-02", "A05")], inject_at_wafer=20)
    base = by_key(run(cfg, 40))
    wafers = {r["wafer_id"] for k, r in by_key(inj).items() if r["value"] != base[k]["value"]}
    assert len(wafers) == 1
    rows = [r for k, r in by_key(inj).items() if r["value"] != base[k]["value"]]
    assert {r["step_id"] for r in rows} == {"DEP"}
    d = [r["value"] - base[trace_key(r)]["value"] for r in rows if r["svid"] == 1001]
    assert all(abs(x + 5.0) < 1e-3 for x in d)  # Vrms −5 V(12.5σ)


def test_value_ramp_grows(cfg, normal):
    """A07 MFC: 주입 뒤 매수가 늘수록 NH3 편차가 커진다."""
    inj = run(cfg, 40, inject=[("EQP-06", "A07")], inject_at_wafer=20)
    base = by_key(normal)
    per_w = defaultdict(list)
    for k, r in by_key(inj).items():
        if r["svid"] == 2001 and r["step_id"] == "DEP" and r["value"] != base[k]["value"]:
            per_w[r["wafer_id"]].append(r["value"] - base[k]["value"])
    means = [sum(v) / len(v) for _, v in sorted(per_w.items())]
    assert len(means) >= 15 and all(b > a for a, b in zip(means, means[1:]))


# ---------------------------------------------------------------- 경로 이상
def window(rows, eq, lo_ms, hi_ms):
    return [r for r in rows if r["equipment_id"] == eq and lo_ms <= ts_to_ms(r["received_ts"]) < hi_ms]


@pytest.mark.parametrize("kind,gone,kept", [
    ("path:PC", {"trace", "equipment_alive"}, {"linktest", "collector_alive"}),
    ("path:LINK", {"trace", "equipment_alive", "linktest"}, {"collector_alive"}),
    ("path:COL", {"trace", "equipment_alive", "linktest", "collector_alive"}, set()),
])
def test_path_down_stops_right_hops(cfg, kind, gone, kept):
    rows = run(cfg, 40, inject=[("EQP-03", kind)], inject_at_wafer=20)
    lo, hi = T0 + 21 * P, T0 + 40 * P
    kinds = Counter(r["record_type"] if r["record_type"] == "trace" else r["hb_kind"] for r in window(rows, "EQP-03", lo, hi))
    assert not (set(kinds) & gone), kinds
    assert set(kinds) == kept
    # 다른 수집기의 장비는 그대로, 같은 수집기(COL-01) 장비는 COL일 때만 끊김
    assert window(rows, "EQP-07", lo, hi)
    assert bool(window(rows, "EQP-01", lo, hi)) == (kind != "path:COL")


def _delay_run(cfg, eq="EQP-05", extra=(), secs=240, inject_s=60, clear_s=None):
    """1초 단위로 돌려 (레코드, 해제 직전까지)를 모은다. inject_s에 path:delay 주입."""
    e = LiveEngine(cfg, start_ms=T0)
    out = []
    for s in range(1, secs + 1):
        if s == inject_s:
            e.inject(eq, "path:delay")
            for x in extra:
                e.inject(eq, x)
        if clear_s is not None and s == clear_s:
            e.clear(eq, "path:delay")
        out += e.advance(T0 + s * 1000)
    return e, out


def _lat(r):
    return ts_to_ms(r["received_ts"]) - ts_to_ms(r["event_ts"])


def test_path_delay_constant_lag_without_loss(cfg, normal):
    _, rows = _delay_run(cfg)
    lo, hi = T0 + 90_000, T0 + 210_000  # 주입(60초) 뒤 2분
    link = [r for r in rows if r["equipment_id"] == "EQP-05" and r.get("hb_kind") in ("linktest", "equipment_alive")
            and lo <= ts_to_ms(r["received_ts"]) <= hi]
    lats = sorted(_lat(r) for r in link)
    pre = sorted(_lat(r) for r in rows if r["equipment_id"] == "EQP-05" and r.get("hb_kind") in ("linktest", "equipment_alive")
                 and ts_to_ms(r["received_ts"]) < T0 + 55_000)  # 주입 전 기준 지연(장비 시계 오차 포함)
    # 수신−발생 중앙값이 주입 전보다 delay_lag_s(15초)만큼 늘었다(±1초)
    assert abs((lats[len(lats) // 2] - pre[len(pre) // 2]) - 15_000) <= 1_000
    # 도착 간격은 그대로 → 기대 주기의 5배(끊김) 이상 공백 없음
    for kind, iv in (("linktest", 10_000), ("equipment_alive", 5_000)):
        arr = sorted({ts_to_ms(r["received_ts"]) for r in link if r["hb_kind"] == kind})
        gaps = [b - a for a, b in zip(arr, arr[1:])]
        assert gaps and max(gaps) < 5 * iv, (kind, gaps)
    # event_ts 그대로·손실 없음: 기준 실행(같은 시드)의 같은 표본이 같은 값으로 다 온다
    base = {trace_key(r): r["value"] for r in normal if r["record_type"] == "trace" and r["equipment_id"] == "EQP-05"}
    got = {trace_key(r): r["value"] for r in rows if r["record_type"] == "trace" and r["equipment_id"] == "EQP-05"}
    early = {k for k in base if ts_to_ms(k[2]) < T0 + 200_000 and k in got}
    assert early and all(got[k] == base[k] for k in early)
    coll = [r for r in rows if r["equipment_id"] == "EQP-05" and r.get("hb_kind") == "collector_alive"]
    assert all(r["received_ts"] == r["event_ts"] for r in coll)  # 수집기 자기 신호는 늦지 않음


def test_path_delay_clear_releases_immediately(cfg):
    e, _ = _delay_run(cfg, secs=100, inject_s=60)
    held = [r for _, _, r in e.pending if r.delayed and r.equipment_id == "EQP-05" and r.recv_ms > e.now_ms]
    assert held
    e.clear("EQP-05", "path:delay")
    out = e.advance(e.now_ms)  # 시간이 안 흘러도 늦게 오던 것이 바로 나온다
    assert sum(1 for r in out if r["equipment_id"] == "EQP-05") >= len(held)
    assert not [1 for _, _, r in e.pending if r.delayed and r.recv_ms > e.now_ms]


def test_path_delay_coexists_with_value_fault(cfg, normal):
    _, rows = _delay_run(cfg, extra=("A07",), inject_s=60)
    base = by_key(normal)
    late = [r for r in rows if r["record_type"] == "trace" and r["equipment_id"] == "EQP-05"
            and r.get("svid") == 2001 and ts_to_ms(r["event_ts"]) > T0 + 120_000
            and ts_to_ms(r["event_ts"]) < T0 + 200_000 and trace_key(r) in base]
    assert late and any(r["value"] != base[trace_key(r)]["value"] for r in late)  # A07 값 이상 적용
    assert min(_lat(r) for r in late) >= 13_000  # 지연도 같이 적용


def test_delay_lag_s_validation(cfg):
    # 0 초과, 5 × equipment_alive 5초 = 25 미만
    for bad in (0, -1, 25, 30, 60):
        with pytest.raises(ValueError, match="delay_lag_s"):
            LiveEngine({**cfg, "delay_lag_s": bad}, start_ms=T0)
    for ok in (1, 11, 15, 24):
        LiveEngine({**cfg, "delay_lag_s": ok}, start_ms=T0)


# ---------------------------------------------------------------- 해제
def test_clear_restores_values(cfg, normal):
    rows = run(cfg, 40, inject=[("EQP-04", "A07")], inject_at_wafer=10, clear_at_wafer=20, clear_eq="EQP-04")
    base = by_key(normal)
    late = [r for k, r in by_key(rows).items() if ts_to_ms(r["event_ts"]) > T0 + 21 * P]
    assert late and all(r["value"] == base[trace_key(r)]["value"] for r in late)


def test_clear_restores_path(cfg):
    rows = run(cfg, 40, inject=[("EQP-03", "path:LINK")], inject_at_wafer=10, clear_at_wafer=20)
    kinds = Counter(r["record_type"] for r in window(rows, "EQP-03", T0 + 21 * P, T0 + 39 * P))
    assert kinds["trace"] > 1500 and kinds["heartbeat"] > 100


def test_clear_one_equipment_keeps_others(cfg):
    e = LiveEngine(cfg, start_ms=T0)
    e.inject("EQP-01", "A06")
    e.inject("EQP-02", "path:LINK")
    assert e.clear("EQP-01") == 1
    assert [(j.equipment_id, j.kind) for j in e.injections] == [("EQP-02", "path:LINK")]
    assert e.clear() == 1 and e.injections == []


def test_multi_value_faults_coexist(cfg, normal):
    """한 장비에 A07(NH3 2001)·A08(히터 1004·1010)을 함께 걸면 같은 웨이퍼에서 두 계통 센서가 다 벗어난다."""
    e = LiveEngine(cfg, start_ms=T0)
    e.inject("EQP-02", "A07")
    e.inject("EQP-02", "A08")
    assert [j.kind for j in e.injections] == ["A07", "A08"]
    rows = []
    for k in range(1, 9):
        rows += e.advance(T0 + k * P)
    base = by_key(normal)
    first = next(j.first_wafer_id for j in e.injections if j.kind == "A07")
    assert e.injections[1].first_wafer_id == first
    sd = {s["svid"]: s["sd"] for s in cfg["sensors"]}
    dev = defaultdict(list)
    for r in rows:
        if r["record_type"] == "trace" and r["equipment_id"] == "EQP-02" and r["wafer_id"] == first \
                and r["step_id"] == "DEP" and trace_key(r) in base:
            dev[r["svid"]].append(r["value"] - base[trace_key(r)]["value"])
    assert dev[2001] and dev[1004] and dev[1010]
    # 첫 영향 웨이퍼는 '설계된 한 매치 분량'만 벗어난다(W1-P3-06 R — 서서히 진행): NH3 +1σ·히터 온도 +0.8σ·히터 출력 −1σ
    assert abs(sum(dev[2001]) / len(dev[2001]) - 1.0 * sd[2001]) < 1e-3  # NH3 유량 ↑
    assert abs(sum(dev[1004]) / len(dev[1004]) - 0.8 * sd[1004]) < 1e-3  # 히터 온도 ↑
    assert abs(sum(dev[1010]) / len(dev[1010]) + 1.0 * sd[1010]) < 1e-3  # 히터 출력 ↓
    assert not dev[9701] or all(abs(x) < 1e-9 for x in dev[9701])  # A06 센서는 그대로


def test_reinject_same_kind_restarts_only_that(cfg):
    e = LiveEngine(cfg, start_ms=T0)
    e.inject("EQP-01", "A07", T0)
    e.inject("EQP-01", "A08", T0)
    e.advance(T0 + 5 * P)
    assert all(j.wafer_n > 0 for j in e.injections)
    e.inject("EQP-01", "A07", T0 + 5 * P)
    by_kind = {j.kind: j for j in e.injections}
    assert len(e.injections) == 2
    assert by_kind["A07"].since_ms == T0 + 5 * P and by_kind["A07"].wafer_n <= 1
    assert by_kind["A08"].since_ms == T0 and by_kind["A08"].wafer_n >= 5


def test_clear_by_kind_and_equipment_and_all(cfg):
    e = LiveEngine(cfg, start_ms=T0)
    for eq, kind in [("EQP-01", "A07"), ("EQP-01", "A08"), ("EQP-01", "path:LINK"), ("EQP-02", "A06")]:
        e.inject(eq, kind)
    assert e.clear("EQP-01", "A07") == 1
    assert [(j.equipment_id, j.kind) for j in e.injections] == [
        ("EQP-01", "A08"), ("EQP-01", "path:LINK"), ("EQP-02", "A06")]
    assert e.clear(kind="A06") == 1  # 장비 없이 kind만
    assert e.clear("EQP-01", "A06") == 0  # 없는 조합
    assert e.clear("EQP-01") == 2 and e.injections == []
    e.inject("EQP-01", "A07")
    e.inject("EQP-02", "path:COL")
    assert e.clear("EQP-02", "path:COL") == 1  # path:COL은 주입한 장비 id로 해제
    assert e.clear() == 1 and e.injections == []


def test_path_and_value_faults_together(cfg):
    """EQP-01 값 이상(A07) + 경로 끊김(LINK): 끊긴 동안 trace는 스풀로 쌓이고, 해제하면 값 이상은 남은 채 스풀이 나간다."""
    e = LiveEngine(cfg, start_ms=T0)
    e.inject("EQP-01", "A07")
    e.inject("EQP-01", "path:LINK")
    rows = []
    for k in range(1, 7):
        rows += e.advance(T0 + k * P)
    assert not [r for r in rows if r["record_type"] == "trace" and r["equipment_id"] == "EQP-01" and ts_to_ms(r["received_ts"]) > T0 + 2 * P]
    assert e.clear("EQP-01", "path:LINK") == 1
    assert [j.kind for j in e.injections] == ["A07"]
    out = e.advance(T0 + 8 * P)
    assert any(r["equipment_id"] == "EQP-01" and r.get("spooled") for r in out)
    assert e.injections[0].wafer_n >= 5  # 끊긴 동안에도 값 이상은 계속 걸렸다


def test_inject_rejects_unknown(cfg):
    e = LiveEngine(cfg, start_ms=T0)
    with pytest.raises(ValueError):
        e.inject("EQP-09", "A05")
    with pytest.raises(ValueError):
        e.inject("EQP-01", "A99")
    assert set(SPEC_KINDS) <= set(VALUE_FAULTS) | set(PATH_FAULTS)


# ---------------------------------------------------------------- HTTP(DB 없이)
def _call(base, method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_http_api(cfg):
    runner = LiveRunner(LiveEngine(cfg, start_ms=T0), writer=None)
    srv = serve(runner, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        runner.tick()
        code, h = _call(base, "GET", "/healthz")
        assert code == 200 and h["status"] == "ok"
        code, s = _call(base, "GET", "/demo/state")
        assert code == 200 and s["running"] and s["wafer_period_s"] == 15 and s["injected"] == []
        assert len(s["equipment"]) == 8
        code, s = _call(base, "POST", "/demo/inject", {"equipment_id": "EQP-03", "kind": "A08"})
        assert code == 200 and [(j["equipment_id"], j["kind"]) for j in s["injected"]] == [("EQP-03", "A08")]
        code, s = _call(base, "POST", "/api/demo/inject", {"equipment_id": "EQP-02", "kind": "path:COL"})
        assert code == 200 and s["injected"][-1]["affected_equipment"] == ["EQP-01", "EQP-02", "EQP-03", "EQP-04"]
        assert _call(base, "POST", "/demo/inject", {"equipment_id": "EQP-03", "kind": "nope"})[0] == 400
        assert _call(base, "POST", "/demo/inject", {"equipment_id": "EQP-99", "kind": "A05"})[0] == 400
        assert _call(base, "POST", "/demo/clear", {"equipment_id": "EQP-77"})[0] == 400
        code, s = _call(base, "POST", "/demo/clear", {"equipment_id": "EQP-03"})
        assert code == 200 and s["cleared"] == 1 and len(s["injected"]) == 1
        code, s = _call(base, "POST", "/demo/clear", {})
        assert code == 200 and s["injected"] == []
        for kind in ("A07", "A08", "path:LINK"):
            _call(base, "POST", "/demo/inject", {"equipment_id": "EQP-04", "kind": kind})
        assert len(_call(base, "GET", "/demo/state")[1]["injected"]) == 3
        assert _call(base, "POST", "/demo/clear", {"equipment_id": "EQP-04", "kind": 7})[0] == 400
        code, s = _call(base, "POST", "/demo/clear", {"equipment_id": "EQP-04", "kind": "A07"})
        assert code == 200 and s["cleared"] == 1 and [j["kind"] for j in s["injected"]] == ["A08", "path:LINK"]
        code, s = _call(base, "POST", "/demo/clear", {"kind": "path:LINK"})
        assert s["cleared"] == 1 and [j["kind"] for j in s["injected"]] == ["A08"]
        _call(base, "POST", "/demo/clear", {})
        assert _call(base, "GET", "/demo/nothing")[0] == 404
    finally:
        srv.shutdown()
        runner.stop_evt.set()
