"""manifest에 적은 이상이 데이터에 실제로 있는지 — 기준 실행(같은 시드, 이상 없음)과 비교한다.

정답표(manifest.anomalies)가 데이터와 어긋나면 진단 평가가 거짓이 되므로, 이 테스트가 정답표의 근거다.
"""

from __future__ import annotations

import math

from conftest import natural_key
from fmc_simulator.contract import ts_to_ms

RULE_DOWN_X = 5      # FMC_수집경로_메타데이터.md §6 예시값
RULE_DELAYED_X = 2


def _by_type(result, t):
    return [a for a in result.anomalies if a["type"] == t]


def _rows(res):
    return res.trace + res.heartbeat + res.event


def _kind(r):
    return r["hb_kind"] if r["record_type"] == "heartbeat" else r["record_type"]


def _in(ts, a):
    return ts_to_ms(a["start_ts"]) <= ts_to_ms(ts) < ts_to_ms(a["end_ts"])


def _max_gap_s(rows, a):
    """창을 포함한 구간에서 수신 간격의 최댓값(초)."""
    t = sorted(ts_to_ms(r["received_ts"]) for r in rows)
    return max(b - x for x, b in zip(t, t[1:])) / 1000


def test_manifest_lists_all_configured_anomalies(result, config):
    assert [a["anomaly_id"] for a in result.anomalies] == [a["anomaly_id"] for a in config["anomalies"]]
    assert {a["type"] for a in result.anomalies} == {"outage", "delay", "drift", "step_shift", "gain_decay", "mfc_drift"}
    cat = {"outage": "path", "delay": "path", "drift": "process", "step_shift": "process",
           "mfc_drift": "process", "gain_decay": "sensor"}
    assert all(a["category"] == cat[a["type"]] for a in result.anomalies)


def test_outage_window_has_no_data_through_that_hop(result, baseline):
    for a in _by_type(result, "outage"):
        silenced = set(a["effects"]["silenced_kinds"])
        eq = a["equipment_id"]
        got = [r for r in _rows(result) if r["equipment_id"] == eq and _kind(r) in silenced and _in(r["received_ts"], a)]
        assert got == [], f"{a['anomaly_id']}: 끊김 창에 데이터가 있다"
        base = [r for r in _rows(baseline) if r["equipment_id"] == eq and _kind(r) in silenced and _in(r["received_ts"], a)]
        counts = {}
        for r in base:
            counts[_kind(r)] = counts.get(_kind(r), 0) + 1
        assert counts == a["effects"]["dropped_rows"] and sum(counts.values()) > 0


def test_outage_keeps_upstream_unaffected_signals(result):
    """구간을 구분할 수 있어야 한다: 통신 끊김이면 수집기 신호는 남고, 설비 끊김이면 linktest도 남는다."""
    for a in _by_type(result, "outage"):
        alive = {"equipment_alive", "linktest", "collector_alive"} - set(a["effects"]["silenced_kinds"])
        for k in alive:
            rows = [r for r in result.heartbeat if r["equipment_id"] == a["equipment_id"]
                    and r["hb_kind"] == k and _in(r["received_ts"], a)]
            assert rows, f"{a['anomaly_id']}: {k}가 창 안에 있어야 한다"


def test_outage_detectable_by_heartbeat_rule(result):
    """늘 '정상'을 돌려주는 가짜 판정기를 막는다: 끊긴 구간의 heartbeat 간격이 down 기준(기대 주기×5)을 넘는다."""
    hop_hb = {"equipment": "equipment_alive", "link": "linktest", "collector": "collector_alive"}
    for a in _by_type(result, "outage"):
        hb = hop_hb[a["params"]["hop_kind"]]
        rows = [r for r in result.heartbeat if r["equipment_id"] == a["equipment_id"] and r["hb_kind"] == hb]
        interval = rows[0]["expected_interval_s"]
        assert _max_gap_s(rows, a) > interval * RULE_DOWN_X, a["anomaly_id"]


def test_rows_lost_only_by_outage(result, baseline):
    dropped = sum(sum(a["effects"]["dropped_rows"].values()) for a in _by_type(result, "outage"))
    assert len(_rows(baseline)) - len(_rows(result)) == dropped
    assert {natural_key(r) for r in _rows(result)} <= {natural_key(r) for r in _rows(baseline)}


def test_delay_shifts_received_ts_only_in_window(result, baseline):
    base = {natural_key(r): r for r in _rows(baseline)}
    delays = _by_type(result, "delay")
    assert delays
    for a in delays:
        d_ms = int(a["params"]["delay_s"] * 1000)
        shifted = 0
        for r in _rows(result):
            if r["equipment_id"] != a["equipment_id"]:
                continue
            b = base[natural_key(r)]
            diff = ts_to_ms(r["received_ts"]) - ts_to_ms(b["received_ts"])
            if _in(b["received_ts"], a) and _kind(r) != "collector_alive":
                assert diff == d_ms
                assert r["event_ts"] == b["event_ts"] and r["sent_ts"] == b["sent_ts"]  # 설비 쪽 시각은 그대로
                shifted += 1
            elif not any(_in(b["received_ts"], o) for o in delays if o["equipment_id"] == a["equipment_id"]):
                assert diff == 0
        assert shifted == sum(a["effects"]["delayed_rows"].values())


def test_delay_detectable_by_heartbeat_rule(result):
    for a in _by_type(result, "delay"):
        rows = [r for r in result.heartbeat if r["equipment_id"] == a["equipment_id"] and r["hb_kind"] == "linktest"]
        assert _max_gap_s(rows, a) > rows[0]["expected_interval_s"] * RULE_DELAYED_X
        late = [r for r in result.trace if r["equipment_id"] == a["equipment_id"]
                and ts_to_ms(r["received_ts"]) - ts_to_ms(r["sent_ts"]) >= a["params"]["delay_s"] * 1000 - 2000]
        assert late, "지연 창의 trace는 송신→수신이 지연만큼 길어야 한다"


def test_drift_changes_only_target_sensor_by_slope(result, baseline):
    base = {natural_key(r): r for r in baseline.trace}
    for a in _by_type(result, "drift"):
        s = ts_to_ms(a["start_ts"])
        slope = a["params"]["slope_per_s"]
        modified = 0
        for r in result.trace:
            b = base[natural_key(r)]
            diff = r["value"] - b["value"]
            target = r["equipment_id"] == a["equipment_id"] and r["svid"] == a["svid"] and _in(r["event_ts"], a)
            if target:
                assert abs(diff - slope * (ts_to_ms(r["event_ts"]) - s) / 1000) < 1e-3
                modified += 1
            elif r["svid"] == a["svid"] and r["equipment_id"] == a["equipment_id"]:
                assert diff == 0
        assert modified == a["effects"]["trace_rows_modified"] > 0


def _value_diffs(result, baseline, a):
    """(대상 설비·SVID 행마다 (결과 행, 기준 행)). 다른 설비·SVID 행은 기준과 같아야 한다(값 이상은 그 SVID만)."""
    base = {natural_key(r): r for r in baseline.trace}
    others = [o for o in result.anomalies if o["type"] in ("drift", "step_shift", "gain_decay", "mfc_drift")]
    pairs = []
    for r in result.trace:
        b = base[natural_key(r)]
        if r["equipment_id"] == a["equipment_id"] and r["svid"] == a["svid"]:
            pairs.append((r, b))
        elif not any(o["equipment_id"] == r["equipment_id"] and o["svid"] == r["svid"] for o in others):
            assert r["value"] == b["value"], r
    return pairs


def test_step_shift_changes_only_one_wafer(result, baseline):
    """Wafer Sliding: 그 웨이퍼(지정 단계)만 offset만큼, 같은 챔버 앞뒤 웨이퍼는 그대로."""
    for a in _by_type(result, "step_shift"):
        p = a["params"]
        modified = 0
        for r, b in _value_diffs(result, baseline, a):
            diff = r["value"] - b["value"]
            if r["wafer_id"] == p["wafer_id"] and (not p["step_ids"] or r["step_id"] in p["step_ids"]):
                assert abs(diff - p["offset"]) < 1e-3 and _in(r["event_ts"], a)
                assert r["chamber_id"] == p["chamber_id"]
                modified += 1
            else:
                assert diff == 0
        assert modified == a["effects"]["trace_rows_modified"] > 0


def test_gain_decay_is_multiplicative_in_window(result, baseline):
    """창 오염: 값이 exp(−k·경과)배. 배경이 0이 아니라 모든 값이 줄어든다 — 더하기 드리프트와 구분된다."""
    for a in _by_type(result, "gain_decay"):
        s = ts_to_ms(a["start_ts"])
        k = a["params"]["decay_per_s"]
        modified = shrunk = 0
        for r, b in _value_diffs(result, baseline, a):
            if _in(r["event_ts"], a):
                g = math.exp(-k * (ts_to_ms(r["event_ts"]) - s) / 1000)
                assert abs(r["value"] - b["value"] * g) < 1e-3
                modified += 1
                shrunk += r["value"] < b["value"]
            else:
                assert r["value"] == b["value"]
        assert modified == a["effects"]["trace_rows_modified"] > 0
        assert shrunk > modified * 0.9
        assert abs(a["effects"]["gain_at_end"] - math.exp(-k * (ts_to_ms(a["end_ts"]) - s) / 1000)) < 1e-4


def test_mfc_drift_only_while_gas_flows(result, baseline, config):
    """MFC 드리프트: 설정값 > 0인 단계에서만 설정값 × %/s × 경과만큼, 가스를 안 흘리는 단계는 그대로."""
    for a in _by_type(result, "mfc_drift"):
        sensor = next(x for x in config["sensors"] if x["svid"] == a["svid"])
        s = ts_to_ms(a["start_ts"])
        pct = a["params"]["slope_pct_per_s"]
        modified = idle = 0
        for r, b in _value_diffs(result, baseline, a):
            sp = sensor["setpoint"].get(r["step_id"], sensor["setpoint"]["default"])
            diff = r["value"] - b["value"]
            if _in(r["event_ts"], a) and sp > 0:
                assert abs(diff - sp * pct / 100 * (ts_to_ms(r["event_ts"]) - s) / 1000) < 1e-3
                modified += 1
            else:
                assert diff == 0
                idle += _in(r["event_ts"], a)
        assert modified == a["effects"]["trace_rows_modified"] > 0
        assert idle > 0, "창 안에 가스를 안 흘리는 단계(PURGE·PUMP)가 있어 그대로인 행이 있어야 한다"
