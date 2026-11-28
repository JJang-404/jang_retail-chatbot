"""늦게 도착 = 지연(2026-11-28, FMC-F001-AC1 보충, 계약 0.3.0 latency_s) — 일정하게 늦게 오는 통신(fmc-live path:delay).

통신 구간을 지나는 레코드(장비 PC equipment_alive·통신 linktest)를 +15초 늦게 받는다(event_ts 그대로, 도착 간격 정상).
수집기 자기 신호(collector_alive)는 늦지 않는다. 경과 시간 규칙(× 2)으로는 안 보이므로 수신 지연 규칙이 잡아야 한다.
"""

from datetime import datetime, timedelta, timezone

import pytest

from fmc_data.alerts import AlertRecorder
from fmc_data.config import load_settings
from fmc_data.judge import DELAYED, DOWN, OK, Rules
from fmc_data.path_engine import HopSeries, PathInput, judge_path, worst_state
from fmc_data.path_store import RunPathStore
from fmc_data.service import UPSTREAM_NOTE_DELAY, FmcData

T0 = datetime(2026, 1, 5, tzinfo=timezone.utc)
R = Rules()
DELAY = (300.0, 600.0)  # 이 사이 발생한 통신 구간 레코드는 +15초 늦게(해제 때 아직 안 온 것은 해제 시각에 받음)
LAG = 15.0


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


def beats(period: float, until: float, base_lat: float, delayed: bool, skew: float = 0.0):
    """period마다 발생(event = 참시각 + skew), 수신 = 참시각 + base_lat(+ LAG). 적재 = 수신 뒤 다음 5초 격자."""
    rows, t = [], 0.0
    while t <= until:
        rcv = t + base_lat
        if delayed and DELAY[0] <= t < DELAY[1]:
            rcv = min(rcv + LAG, max(rcv, DELAY[1]))
        ing = (int(rcv // 5) + 1) * 5
        rows.append((at(ing), at(rcv), period, at(t + skew)))
        t += period
    return rows


def path(delay=True, until=800.0, pc_skew=0.0) -> PathInput:
    return PathInput("EQP-03", [
        HopSeries("COL-01", "collector", beats(5, until, 0.0, False)),
        HopSeries("EQP-03", "equipment", beats(5, until, 0.1, delay, pc_skew)),
        HopSeries("LINK-03", "link", beats(10, until, 0.2, delay)),
    ], [at(5 * k) for k in range(1, int(until // 5) + 1)], at(5))


def judge(inp, t, **kw):
    return judge_path(inp, at(t), R, 5.0, 3600.0, "BRONZE", **kw)


def hop(r, hop_id):
    return next(h for h in r.hops if h.hop_id == hop_id)


def test_정상이면_수신지연은_작고_모두_정상():
    r = judge(path(delay=False), 400)
    assert (r.diagnosis.hop_id, r.diagnosis.state) == (None, OK)
    assert hop(r, "LINK-03").latency_s == 0.2 and hop(r, "EQP-03").latency_s == 0.1
    assert hop(r, "COL-01").latency_s == 0.0 and hop(r, "BRONZE").latency_s is None


def test_통신_일정지연은_도착간격이_정상이어도_계속_지연_원인은_LINK():
    inp = path()
    for t in range(360, 600, 20):  # 지연이 자리 잡은 뒤 여러 판정 시각
        r = judge(inp, t)
        link, pc = hop(r, "LINK-03"), hop(r, "EQP-03")
        assert link.gap_s < 2 * 10  # 경과 시간 규칙으로는 정상(도착 간격 그대로)
        assert link.state == DELAYED and link.by_latency and link.latency_s == 15.2, t
        assert pc.state == DELAYED and pc.latency_s == 15.1, t  # 장비 PC 신호도 통신을 지나 같이 늦다
        assert (r.diagnosis.hop_id, r.diagnosis.state) == ("LINK-03", DELAYED), t
        assert r.owner == "네트워크 담당"
        assert worst_state(r.hops) == DELAYED


def test_장비행은_지연_장비PC는_확인불가_faults는_LINK가_원인():
    r = judge(path(), 500)
    faults = {f["hop_id"]: f for f in FmcData.faults_list(r, 2.0)}
    assert set(faults) == {"EQP-03", "LINK-03"}
    assert faults["LINK-03"]["cause"] and faults["LINK-03"]["state"] == DELAYED and faults["LINK-03"]["latency_s"] == 15.2
    assert faults["LINK-03"]["since"] is not None and faults["LINK-03"]["since"] <= "2026-01-05T00:08:20.000Z"  # 미래 아님
    assert not faults["EQP-03"]["cause"] and faults["EQP-03"]["state"] == "unknown"
    assert faults["EQP-03"]["note"] == UPSTREAM_NOTE_DELAY  # 원인 LINK가 지연 → '상류 지연'
    hops = {h["hop_id"]: h for h in FmcData.hops_list(r)}
    assert hops["LINK-03"]["latency_s"] == 15.2 and hops["COL-01"]["state"] == OK
    d = FmcData.diagnosis_dict(r)
    assert d["state"] == DELAYED and d["hop_id"] == "LINK-03" and "늦게 도착" in d["message"]


def test_늦게도착_규칙은_끊김을_만들지_않는다():
    inp = path()
    for t in range(200, 800, 5):
        r = judge(inp, t)
        assert all(h.state != DOWN for h in r.hops), t
        assert r.diagnosis.state != DOWN, t


def test_지연이_풀리면_되튐방지_뒤_정상으로_돌아온다():
    inp = path()
    assert hop(judge(inp, 595), "LINK-03").state == DELAYED
    back = next(t for t in range(600, 800, 5) if judge(inp, t).diagnosis.state == OK)
    assert back <= 640  # 통신 10초 주기: 새 정상 레코드 3건이 중앙값을 바꾸고 + 연속 2주기 ok
    for t in range(back, 800, 5):
        r = judge(inp, t)
        assert r.diagnosis.state == OK and worst_state(r.hops) == OK, t


def test_판정루프_전이는_지연_한번_정상_한번_깜박임_없음():
    inp, rec, rows = path(), AlertRecorder(), []
    for t in range(200, 800, 5):
        r = judge(inp, t)
        rows += rec.observe(at(t), "EQP-03", r.diagnosis, {h.hop_id: h.label for h in r.hops})
    seq = [(x["hop_id"], x["to_state"]) for x in rows]
    assert ("LINK-03", DELAYED) in seq
    assert seq[-1][1] == OK
    assert seq == [("LINK-03", DELAYED), ("LINK-03", OK)]  # 시작부터 해제까지 지연 1행, 정상(복귀) 1행
    assert sum(1 for s in seq if s == ("LINK-03", DELAYED)) == 1  # 지연 동안 깜박이지 않음
    assert all(s[1] != DOWN for s in seq)


def test_장비_시계오차는_기준지연을_빼서_오경보가_없다():
    inp = path(delay=False, pc_skew=-6.0)  # 장비 시계가 6초 늦음 → 수신 − 발생 = 6.1초 > 장비 PC 기대 주기 5초
    r = judge(inp, 400)
    assert hop(r, "EQP-03").latency_s == 6.1
    assert (r.diagnosis.hop_id, r.diagnosis.state) == (None, OK)  # 기준 지연(6.1초)을 빼면 0
    r = judge(inp, 400, latency_baseline=False)
    assert hop(r, "EQP-03").state == DELAYED  # 빼지 않으면 오경보 — 그래서 기본은 뺀다


def test_시계오차가_있어도_통신지연은_잡는다():
    r = judge(path(pc_skew=-1.5), 500)  # fmc-live EQP-07 clock_skew −1.5초
    assert (r.diagnosis.hop_id, r.diagnosis.state) == ("LINK-03", DELAYED)


def test_FMC_LATENCY_X_0이면_늦게도착_판정_끔():
    r = judge(path(), 500, latency_x=0.0)
    assert hop(r, "LINK-03").state == OK and hop(r, "LINK-03").latency_s == 15.2


def test_설정_기본값과_환경변수():
    s = load_settings({})
    assert (s.latency_n, s.latency_x, s.latency_baseline) == (5, 1.0, True)
    s = load_settings({"FMC_LATENCY_N": "3", "FMC_LATENCY_X": "1.5", "FMC_LATENCY_BASELINE": "0"})
    assert (s.latency_n, s.latency_x, s.latency_baseline) == (3, 1.5, False)


def test_요약행은_발생시각이_없어_지연을_세지_않는다():
    h = HopSeries("X", "link", [(at(5), at(4), 10.0, None), (at(15), at(14), 10.0, at(2)), (at(25), at(24), 10.0, at(12))])
    assert h.latency_at(at(5), 5) == (None, None, None)
    assert h.latency_at(at(30), 5) == (12.0, 12.0, 12.0)


class _Repo:
    """path_store가 읽는 hb_rows 8열(발생 시각 포함) — PgRepo.hb_rows와 같은 모양."""

    def __init__(self, inp):
        self.rows = [("EQP-03", h.hop_id, ing, rcv, exp, "x", h.hop_kind, evt)
                     for h in inp.hops for ing, rcv, exp, evt in h.rows]

    def hb_summary(self, run_id, until):
        return []

    def hb_rows(self, run_id, after):
        return [r for r in self.rows if after is None or r[2] > after]

    def stage_summary(self, run_id, until):
        return []

    def stage_rows(self, run_id, after):
        return []


def test_메모리_저장소도_발생시각을_들고_같은_판정():
    inp = path()
    st = RunPathStore(_Repo(inp), "live", keep_s=3605 + 300)
    st.refresh(at(500))
    built = st.build("EQP-03", at(500) - timedelta(seconds=3605), at(500), at(5))
    built.stage_ingests = inp.stage_ingests
    a, b = judge(inp, 500), judge(built, 500)
    assert [(h.hop_id, h.state, h.latency_s) for h in a.hops] == [(h.hop_id, h.state, h.latency_s) for h in b.hops]
    assert b.diagnosis == a.diagnosis


def test_시뮬레이터_샘플_A04_통신지연을_지연으로_계속_잡고_풀리면_정상(replayed):
    """정본 샘플 A04: EQP-07 LINK-07 200~260초 +15초 지연(장비 시계 −1.5초). 경과 규칙만으로는 시작 때 잠깐만 보였다."""
    sim, repo, _ = replayed
    svc = FmcData(repo, load_settings({}))
    for s in range(215, 285, 5):
        r = svc.path_result("sample", "EQP-07", sim.start + timedelta(seconds=s))
        assert (r.diagnosis.hop_id, r.diagnosis.state) == ("LINK-07", DELAYED), s
        assert worst_state(r.hops) == DELAYED and all(h.state != DOWN for h in r.hops), s
    r = svc.path_result("sample", "EQP-07", sim.start + timedelta(seconds=250))
    assert hop(r, "LINK-07").latency_s == pytest.approx(15.1, abs=0.1)
    assert hop(r, "EQP-07").latency_s == pytest.approx(16.5, abs=0.1)  # 15초 + 장비 시계 오차 1.5초
    r = svc.path_result("sample", "EQP-07", sim.start + timedelta(seconds=290))
    assert r.diagnosis.state == OK and hop(r, "EQP-07").latency_s == pytest.approx(1.6, abs=0.1)  # 시계 오차만 — 정상
