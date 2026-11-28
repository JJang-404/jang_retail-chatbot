"""챔버 세정 주기(v0.2) — 누적 드리프트는 (설비, 챔버)마다 '세정 뒤 처리한 웨이퍼 수'로 쌓이고 세정에서만 돌아온다.

v0.1 버그: 드리프트에 Lot 안 자리 번호(slot_no − 1)를 곱해서 Lot마다 0으로 돌아가고 두 챔버가 같은 값을 썼다.
잡음 0 설정(quiet_config)으로 설정값이 그대로 나오게 해 모델을 정확히 검사한다.
"""

from __future__ import annotations

import copy
from collections import defaultdict

import pytest

from conftest import quiet_config
from fmc_simulator.contract import ts_to_ms
from fmc_simulator.generate import simulate

HF, NF3, N367, F703 = 1001, 2003, 9701, 9703


@pytest.fixture(scope="module")
def quiet(config):
    return simulate(quiet_config(config))


def _wafers(res, eq, chamber=None):
    """(설비[, 챔버])의 웨이퍼를 처리 순서대로: [(wafer_id, chamber_id, wafers_since_clean, 첫 event_ts ms)]."""
    first: dict[str, tuple] = {}
    for r in res.trace:
        if r["equipment_id"] != eq or r["wafer_id"] is None or (chamber and r["chamber_id"] != chamber):
            continue
        t = ts_to_ms(r["event_ts"])
        if r["wafer_id"] not in first or t < first[r["wafer_id"]][3]:
            first[r["wafer_id"]] = (r["wafer_id"], r["chamber_id"], r["wafers_since_clean"], t)
    return sorted(first.values(), key=lambda x: x[3])


def _hf_dep(res, eq):
    return [r for r in res.trace if r["equipment_id"] == eq and r["svid"] == HF and r["step_id"] == "DEP"]


def _clean_starts(res, eq, chamber):
    return [ts_to_ms(e["event_ts"]) for e in res.event
            if e["equipment_id"] == eq and e["chamber_id"] == chamber and e["event_kind"] == "CLEAN_START"]


def test_drift_uses_wafers_since_clean_not_slot(quiet, config):
    """HF Vrms(DEP) = 250 + 0.33 × wafers_since_clean — 자리 번호가 아니다."""
    sensor = next(s for s in config["sensors"] if s["svid"] == HF)
    delta = sensor["per_wafer_delta"]["DEP"]
    rows = [r for eq in config["equipment"] for r in _hf_dep(quiet, eq["id"])]
    assert rows
    for r in rows:
        assert r["value"] == round(sensor["setpoint"]["DEP"] + delta * r["wafers_since_clean"], 4), r
    # 옛 규칙(slot_no − 1)과 다른 행이 실제로 있다 — 챔버 둘·시작 상태·세정 때문에
    assert sum(r["wafers_since_clean"] != r["slot_no"] - 1 for r in rows) > len(rows) / 2


def test_counter_is_per_chamber_and_reset_only_by_clean(quiet, config):
    every = config["chamber_cycle"]["clean_every_wafers"]
    cleaned = 0
    for eq in config["equipment"]:
        for ch in eq["chambers"]:
            ws = _wafers(quiet, eq["id"], ch)
            cleans = _clean_starts(quiet, eq["id"], ch)
            assert ws[0][2] == eq["initial_wafers_since_clean"].get(ch, 0)
            for prev, cur in zip(ws, ws[1:]):
                n_clean = sum(prev[3] < c < cur[3] for c in cleans)
                if n_clean:
                    assert prev[2] + 1 == every and cur[2] == 0, (eq["id"], ch, prev, cur)
                    cleaned += 1
                else:
                    assert cur[2] == prev[2] + 1, (eq["id"], ch, prev, cur)
            assert len(cleans) == sum(1 for p, c in zip(ws, ws[1:]) if c[2] == 0)
    assert cleaned == 2  # 샘플: EQP-03 CH-A 1번, EQP-07 CH-A 1번


def test_other_chamber_keeps_drifting_across_clean(quiet):
    """EQP-03: CH-A가 세정된 동안·뒤에도 CH-B는 0으로 돌아가지 않는다(챔버마다 따로)."""
    clean_a = _clean_starts(quiet, "EQP-03", "CH-A")
    clean_b = _clean_starts(quiet, "EQP-03", "CH-B")
    assert len(clean_a) == 1 and clean_b == []
    b = _wafers(quiet, "EQP-03", "CH-B")
    before = [w for w in b if w[3] < clean_a[0]]
    after = [w for w in b if w[3] > clean_a[0]]
    assert before and after and after[0][2] == before[-1][2] + 1
    a_after = [w for w in _wafers(quiet, "EQP-03", "CH-A") if w[3] > clean_a[0]]
    assert a_after[0][2] == 0
    # 세정 직후 같은 시각대에 두 챔버의 HF Vrms(DEP) 값이 크게 다르다(CH-A 리셋, CH-B 누적)
    hf = {w: r["value"] for r in _hf_dep(quiet, "EQP-03") for w in [r["wafer_id"]]}
    assert after[0][2] > 0 and abs(hf[after[0][0]] - hf[a_after[0][0]] - 0.33 * after[0][2]) < 1e-6


def test_drift_carries_across_lots(config):
    """Lot이 바뀌어도 챔버 수는 이어진다. 세정 주기가 Lot 경계와 상관없이 돈다."""
    cfg = quiet_config(config)
    cfg["chamber_cycle"]["clean_every_wafers"] = 15
    for eq in cfg["equipment"]:
        eq.update(lots=2, wafers_per_lot=10)
        eq.pop("initial_wafers_since_clean", None)
    res = simulate(cfg)
    # EQP-03: 챔버마다 Lot당 5장 → 10장, 세정 없음. 두 번째 Lot 첫 장 = 첫 Lot 마지막 장 + 1
    for ch in ("CH-A", "CH-B"):
        ws = _wafers(res, "EQP-03", ch)
        assert [w[2] for w in ws] == list(range(10))
        lot2 = next(w for w in ws if w[0].startswith("LOT-03-0002"))
        assert lot2[2] == 5
    rows = {r["wafer_id"]: r["value"] for r in _hf_dep(res, "EQP-03")}
    assert rows["LOT-03-0002-W01"] == round(250 + 0.33 * 5, 4)  # v0.1이면 250(리셋)
    # EQP-07: 한 챔버 20장, 15장 뒤 세정 → 두 번째 Lot 6번째 장에서 0
    ws = _wafers(res, "EQP-07")
    assert [w[2] for w in ws] == list(range(15)) + list(range(5))
    assert ws[15][0] == "LOT-07-0002-W06"


def test_no_chamber_cycle_means_no_clean(config):
    """chamber_cycle이 없는 설정(v0.1 설정 그대로 — 예: 다른 서비스의 시나리오 설정)은 세정 없이 돈다."""
    cfg = quiet_config(config)
    del cfg["chamber_cycle"]
    res = simulate(cfg)
    assert not any(r["recipe_id"] == "RCP-CLEAN" for r in res.trace)
    assert not any(e["event_kind"].startswith(("CLEAN", "PRECOAT")) for e in res.event)
    ws = _wafers(res, "EQP-07")
    assert [w[2] for w in ws] == list(range(12, 12 + 25))


def test_clean_rows_and_gas_flows(quiet, config):
    clean = [r for r in quiet.trace if r["recipe_id"] == "RCP-CLEAN"]
    assert {r["step_id"] for r in clean} == {"NF3_CLEAN", "PRECOAT"}
    assert all(r["wafers_since_clean"] is None and r["trace_id"] == 2 for r in clean)
    proc = [r for r in quiet.trace if r["recipe_id"] == "RCP-SIN-A"]
    assert all(r["trace_id"] == 1 for r in proc)
    assert not any(r["svid"] == NF3 for r in proc), "증착 수집 계획에는 NF3 유량이 없다"
    assert all(r["value"] == 2500.0 for r in clean if r["svid"] == NF3 and r["step_id"] == "NF3_CLEAN")
    assert all(r["value"] == 0.0 for r in clean if r["svid"] == NF3 and r["step_id"] == "PRECOAT")
    nh3_dep = [r["value"] for r in proc if r["svid"] == 2001 and r["step_id"] == "DEP"]
    assert nh3_dep and max(nh3_dep) <= 100.0  # 수업: NH3 100 sccm 이하


def test_spoes_f703_endpoint_near_20_percent(quiet, config):
    """SP-OES F 703 nm(9703, Clean 채널): 증착 수집 계획에는 없고, NF3 세정 중 오르다 종말점(단계 시간의 약 20%)에서 평탄."""
    dur = next(s["duration_s"] for s in config["recipes"]["RCP-CLEAN"]["steps"] if s["step_id"] == "NF3_CLEAN")
    assert not any(r["svid"] == F703 and r["step_id"] == "DEP" for r in quiet.trace), "F 703은 Clean 채널 — 증착 수집 계획에서 뺌"
    by_clean: dict[tuple, list] = defaultdict(list)
    for r in quiet.trace:
        if r["svid"] == F703 and r["step_id"] == "NF3_CLEAN":
            by_clean[(r["equipment_id"], r["chamber_id"])].append(r)
    assert len(by_clean) == 2
    for rows in by_clean.values():
        rows.sort(key=lambda r: r["event_ts"])
        v = [r["value"] for r in rows]
        assert len(v) == dur
        assert all(b >= a for a, b in zip(v, v[1:])), "오르기만 하다 평탄"
        ep = next(i for i, x in enumerate(v) if x == max(v)) / dur
        assert 0.18 <= ep <= 0.25, ep  # 수업 B-8: 종말점 = 레시피 세정 시간의 약 18~25%
        assert v[0] < max(v) / 2


def test_svid_names_match_lecture_table(config):
    """SP-OES SVID 이름은 강의 표(개요 p.36)와 같아야 한다: 9701 = N 367(Process), 9703 = F 703(Clean)."""
    names = {int(s["svid"]): s["name"] for s in config["sensors"]}
    assert names[9701] == "SPOES_N367"
    assert names[9703] == "SPOES_F703"


def test_spoes_n367_high_during_dep(quiet):
    """9701 N 367 nm: 증착(SiN, NH3) 중 질소 발광이 배경보다 크다."""
    dep = [r["value"] for r in quiet.trace if r["svid"] == N367 and r["step_id"] == "DEP"]
    other = [r["value"] for r in quiet.trace if r["svid"] == N367 and r["step_id"] in ("PURGE", "PUMP")]
    assert dep and other and min(dep) > max(other)


@pytest.mark.parametrize("svid,slope", [(1010, 0.40), (1011, 0.11), (1012, 0.11), (1013, -0.066)])
def test_mv_sensors_follow_wafers_since_clean(quiet, config, svid, slope):
    """조작값 센서(히터 출력·APC 개도·매처 Load/Tune)는 세정 뒤 매수에 따라 강의 기울기로 움직인다(잡음 0 실행)."""
    sensor = next(s for s in config["sensors"] if int(s["svid"]) == svid)
    base = float(sensor["setpoint"].get("DEP", sensor["setpoint"]["default"]))
    rows = [r for r in quiet.trace if r["svid"] == svid and r["step_id"] == "DEP"]
    assert rows
    for r in rows:
        assert r["value"] == pytest.approx(base + slope * r["wafers_since_clean"], abs=1e-9)


def test_events_consistent_with_trace(baseline, config):
    """WAFER_START 뒤에 그 웨이퍼 trace가 있고(전부 START~END 안), CLEAN·PRECOAT 이벤트가 세정 행을 감싼다."""
    ev = defaultdict(list)
    for e in baseline.event:
        ev[(e["equipment_id"], e["event_kind"])].append(e)
    for eq in config["equipment"]:
        eid = eq["id"]
        assert len(ev[(eid, "LOT_START")]) == len(ev[(eid, "LOT_END")]) == eq["lots"]
        starts = {e["wafer_id"]: e for e in ev[(eid, "WAFER_START")]}
        ends = {e["wafer_id"]: e for e in ev[(eid, "WAFER_END")]}
        assert len(starts) == eq["lots"] * eq["wafers_per_lot"] and set(starts) == set(ends)
        for w, s in starts.items():
            rows = [r for r in baseline.trace if r["equipment_id"] == eid and r["wafer_id"] == w]
            assert rows, w
            lo, hi = ts_to_ms(s["event_ts"]), ts_to_ms(ends[w]["event_ts"])
            assert all(lo <= ts_to_ms(r["event_ts"]) < hi for r in rows)
            assert all(r["chamber_id"] == s["chamber_id"] and r["wafers_since_clean"] == s["wafers_since_clean"]
                       for r in rows)
        for kind, step in (("CLEAN", "NF3_CLEAN"), ("PRECOAT", "PRECOAT")):
            pairs = [(ts_to_ms(a["event_ts"]), ts_to_ms(b["event_ts"]), a["chamber_id"])
                     for a, b in zip(sorted(ev[(eid, f"{kind}_START")], key=lambda e: e["event_ts"]),
                                     sorted(ev[(eid, f"{kind}_END")], key=lambda e: e["event_ts"]))]
            assert pairs
            rows = [r for r in baseline.trace if r["equipment_id"] == eid and r["step_id"] == step]
            for r in rows:
                t = ts_to_ms(r["event_ts"])
                assert any(lo <= t < hi and ch == r["chamber_id"] for lo, hi, ch in pairs), r
            for lo, hi, ch in pairs:
                assert any(lo <= ts_to_ms(r["event_ts"]) < hi for r in rows)
    assert all(e["ceid"] == config["ceid"][e["event_kind"]] for e in baseline.event)


def test_sample_no_counts_missing_samples(result, baseline):
    """SMPLN: (설비, 챔버, trace_id)마다 1부터 빈칸 없이(기준 실행). 끊김이 있으면 빈 번호로 빠진 표본을 셀 수 있다."""
    def samples(res):
        out: dict[tuple, dict[int, set]] = defaultdict(lambda: defaultdict(set))
        for r in res.trace:
            out[(r["equipment_id"], r["chamber_id"], r["trace_id"])][r["sample_no"]].add(r["event_ts"])
        return out
    base, got = samples(baseline), samples(result)
    missing = 0
    for key, by_no in base.items():
        assert sorted(by_no) == list(range(1, len(by_no) + 1)), key
        assert all(len(ts) == 1 for ts in by_no.values()), "같은 표본 번호 = 같은 시각"
        missing += len(set(by_no) - set(got.get(key, {})))
    assert missing > 0  # 샘플의 끊김(A01~A03) 동안 빠진 표본


def test_received_ts_basis_default_is_collector(result):
    assert {r["received_ts_basis"] for r in result.trace + result.heartbeat + result.event} == {"collector"}


def test_initial_state_defaults_to_zero(config):
    cfg = quiet_config(config)
    for eq in cfg["equipment"]:
        eq.pop("initial_wafers_since_clean", None)
    res = simulate(copy.deepcopy(cfg))
    assert _wafers(res, "EQP-07")[0][2] == 0
