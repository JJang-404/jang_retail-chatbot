"""fmc-live 스풀(W1-P3-06 I) 단위 테스트 — DB 없음.

요구: 네트워크가 끊겨도 데이터를 잃지 않게. 끊김(path:LINK·PC·COL) 동안 수집기에는 trace가 0건,
해제 뒤 쌓인 trace가 빠짐없이(기준 실행과 같은 표본·같은 값·같은 event_ts) 늦게 도착하고, 수집기 일련번호는 빈 번호가 없다.
넘칠 때 정책(drop_oldest·drop_newest)과 끈 경우(예전처럼 손실)도 본다.
"""

from __future__ import annotations

import copy
from collections import defaultdict

import pytest

from fmc_simulator.contract import producer_fields, record_errors, ts_to_ms
from fmc_simulator.live_engine import LiveEngine, load_config, spool_settings

T0 = 1_800_000_000_000
P = 15_000
ON, OFF, END = 10, 20, 40  # 10번째 주기에 끊고 20번째에 풀고 40까지
COL01 = ["EQP-01", "EQP-02", "EQP-03", "EQP-04"]


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def cfg_with(cfg, **spool):
    c = copy.deepcopy(cfg)
    c["spool"] = {**c.get("spool", {}), **spool}
    return c


def run(cfg, kind=None, eq="EQP-03", spool=None, states=None):
    e = LiveEngine(cfg, start_ms=T0, spool=spool)
    out = []
    for k in range(1, END + 1):
        if kind and k - 1 == ON:
            e.inject(eq, kind)
        if kind and k - 1 == OFF:
            if states is not None:
                states["during"] = e.state()
            e.clear()
        out += e.advance(T0 + k * P)
        if states is not None and k - 1 == OFF:
            states["after"] = e.state()
    return e, out


def traces(rows, eqs):
    return [r for r in rows if r["record_type"] == "trace" and r["equipment_id"] in eqs]


def key(r):
    return (r["equipment_id"], r["svid"], r["event_ts"])


@pytest.fixture(scope="module")
def base(cfg):
    return run(cfg)[1]


@pytest.fixture(scope="module")
def link(cfg):
    st: dict = {}
    e, rows = run(cfg, "path:LINK", states=st)
    return e, rows, st


# 끊기기 전에 만들어져 끝(END)까지 받았어야 할 표본 — 기준 실행 기준(끝 부근의 아직 수신 대기분은 뺌)
def expected(base, eqs):
    return {key(r): r for r in traces(base, eqs) if ts_to_ms(r["received_ts"]) < T0 + (END - 2) * P}


@pytest.mark.parametrize("kind,eqs", [("path:LINK", ["EQP-03"]), ("path:PC", ["EQP-03"]), ("path:COL", COL01)])
def test_outage_no_data_then_all_arrive(cfg, base, kind, eqs):
    e, rows = run(cfg, kind)
    tr = traces(rows, eqs)
    # 1) 끊긴 동안(주입 다음 주기 ~ 해제) 수집기 수신 trace 0건
    during = [r for r in tr if T0 + (ON + 1) * P <= ts_to_ms(r["received_ts"]) < T0 + OFF * P]
    assert during == []
    # 2) 해제 뒤 쌓인 것이 모두 도착: 기준 실행의 표본이 빠짐없이, 같은 값·같은 event_ts로
    got = {key(r): r for r in tr}
    exp = expected(base, eqs)
    missing = set(exp) - set(got)
    assert not missing, len(missing)
    assert all(got[k]["value"] == exp[k]["value"] for k in exp)
    # 3) 스풀 건수 = 넣은 건수 = 다시 받은 건수, 남은 것 없음, 넘쳐 버린 것 없음
    sp = [r for r in tr if r.get("spooled")]
    assert sp and len(sp) == sum(e.spool_in[q] for q in eqs) == sum(e.spool_out[q] for q in eqs)
    assert all(not e.spool[q] for q in eqs) and all(e.spool_overflow[q] == 0 for q in eqs)
    # 4) 다시 보낸 것은 해제 시각 뒤에 수신, event_ts는 끊긴 구간 안(늦게 온 데이터), spool_delay_s > 0
    assert all(ts_to_ms(r["received_ts"]) >= T0 + OFF * P for r in sp)
    assert all(ts_to_ms(r["event_ts"]) < T0 + OFF * P + 2_500 for r in sp)  # 설비 시계 어긋남(최대 +2초) 감안
    assert all(r["spool_delay_s"] > 0 for r in sp)
    assert max(r["spool_delay_s"] for r in sp) >= (OFF - ON - 1) * P / 1000
    # 5) 다른 수집기 장비는 스풀 없음
    assert not [r for r in rows if r.get("spooled") and r["equipment_id"] not in eqs]


def test_seq_contiguous_and_ids_unique(link):
    _, rows, _ = link
    ids = [r["collect_id"] for r in rows]
    assert len(ids) == len(set(ids))
    seq = defaultdict(list)
    for r in rows:
        seq[r["equipment_id"]].append(r["collector_seq"])
    for eq, s in seq.items():
        assert s == list(range(1, len(s) + 1)), eq


def test_flush_in_original_order(link):
    _, rows, _ = link
    sp = [r for r in rows if r.get("spooled")]
    ev = [ts_to_ms(r["event_ts"]) for r in sp]
    rc = [ts_to_ms(r["received_ts"]) for r in sp]
    assert ev == sorted(ev) and rc == sorted(rc)


def test_heartbeat_not_spooled(link):
    """생존 신호(Stream 1 성격)는 쌓지 않는다 — 끊김 판정이 그대로 되도록."""
    e, rows, _ = link
    assert not [r for r in rows if r["record_type"] == "heartbeat" and r.get("spooled")]
    assert e.dropped.get("EQP-03", 0) > 0
    hb = [r for r in rows if r["equipment_id"] == "EQP-03" and r.get("hb_kind") == "equipment_alive"
          and T0 + (ON + 1) * P <= ts_to_ms(r["received_ts"]) < T0 + OFF * P]
    assert hb == []


def test_contract_fields(link):
    _, rows, _ = link
    sp = [r for r in rows if r.get("spooled")]
    normal = [r for r in rows if not r.get("spooled")]
    assert all(list(r) == producer_fields(r["record_type"]) for r in normal[:3000])
    assert all(list(r) == producer_fields("trace") + ["spooled", "spool_delay_s"] for r in sp)
    assert [x for r in sp[:500] for x in record_errors(r)] == []  # 추가 필드는 계약 검사기를 그대로 통과


def test_state_fields(link):
    e, rows, st = link
    d = {x["equipment_id"]: x for x in st["during"]["equipment"]}
    assert d["EQP-03"]["spool_pending"] > 0 and d["EQP-01"]["spool_pending"] == 0
    assert st["during"]["spool"]["enabled"] is True and st["during"]["spool"]["pending_total"] == d["EQP-03"]["spool_pending"]
    a = st["after"]
    lf = a["last_flush"]
    n = sum(1 for r in rows if r.get("spooled"))
    assert lf["equipment_id"] == "EQP-03" and lf["count"] == n == d["EQP-03"]["spool_pending"]
    assert 0 < lf["seconds"] <= n / e.spool_cfg["flush_rate_per_s"] + 0.01
    assert lf["max_delay_s"] > 0
    after = {x["equipment_id"]: x for x in a["equipment"]}
    assert after["EQP-03"]["spool_pending"] == 0 and after["EQP-03"]["last_flush"] == lf


def test_spool_off_loses_data(cfg, base):
    """끄면 예전 동작: 끊긴 동안의 trace는 버려지고 spooled 표시 없음."""
    e, rows = run(cfg, "path:LINK", spool=False)
    got = {key(r) for r in traces(rows, ["EQP-03"])}
    exp = expected(base, ["EQP-03"])
    assert len(set(exp) - got) > 500
    assert not any(r.get("spooled") for r in rows)
    assert e.spool_in["EQP-03"] == 0


@pytest.mark.parametrize("policy", ["drop_oldest", "drop_newest"])
def test_overflow_policy(cfg, base, policy):
    e, rows = run(cfg_with(cfg, max_records=100, overflow=policy), "path:LINK")
    sp = [r for r in rows if r.get("spooled")]
    assert len(sp) == 100
    assert e.spool_overflow["EQP-03"] == e.spool_in["EQP-03"] - 100 > 0
    lost = [r for r in traces(base, ["EQP-03"])
            if T0 + (ON + 1) * P <= ts_to_ms(r["received_ts"]) < T0 + OFF * P]
    ev_lost = sorted(ts_to_ms(r["event_ts"]) for r in lost)
    ev_sp = sorted(ts_to_ms(r["event_ts"]) for r in sp)
    if policy == "drop_oldest":  # 가장 새 100건이 남는다
        assert ev_sp[-1] >= ev_lost[-1] and ev_sp[0] > ev_lost[0]
    else:  # 가장 오래된 100건이 남는다
        assert ev_sp[0] <= ev_lost[0] and ev_sp[-1] < ev_lost[-1]


def test_spool_settings_forms(cfg):
    assert spool_settings({"spool": False})["enabled"] is False
    assert spool_settings({})["enabled"] is True and spool_settings({})["max_records"] == 10_000
    assert spool_settings(cfg)["overflow"] == "drop_oldest"
    assert spool_settings(cfg, enabled=False)["enabled"] is False
    with pytest.raises(ValueError):
        spool_settings({"spool": {"overflow": "keep"}})


def test_normal_run_unchanged_by_spool(cfg, base):
    """주입이 없으면 스풀은 아무것도 바꾸지 않는다(켜고 끈 결과가 같다)."""
    _, off = run(cfg, spool=False)
    assert off == base
