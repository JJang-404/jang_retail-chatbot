"""경로 판정 엔진 — 관측 행으로 주기를 다시 돌려 구간 상태·원인 구간을 낸다(DB 없음)."""

from datetime import datetime, timedelta, timezone

from fmc_data.judge import DELAYED, DOWN, OK, PENDING, Rules
from fmc_data.path_engine import HopSeries, PathInput, grid, judge_path, worst_state

T0 = datetime(2026, 1, 5, tzinfo=timezone.utc)
R = Rules()


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


def beats(period: float, until: float, stop: tuple[float, float] | None = None, lag: float = 0.0):
    """period마다 수신(지연 lag), stop=(시작, 끝) 동안은 안 옴. 적재 = 다음 5초 격자."""
    rows, t = [], 0.0
    while t <= until:
        if not (stop and stop[0] <= t < stop[1]):
            rcv = t + lag
            ing = (int(rcv // 5) + 1) * 5
            rows.append((at(ing), at(rcv), period))
        t += period
    return rows


def path(eq_stop=None, link_stop=None, col_stop=None, until=200.0) -> PathInput:
    # 설비 신호는 통신·수집기를 거쳐야 보인다 → 뒤 구간이 끊기면 앞 구간 신호도 함께 사라진다
    link_all = [s for s in (link_stop, col_stop) if s]
    eq_all = [s for s in (eq_stop, link_stop, col_stop) if s]

    def merged(stops):
        if not stops:
            return None
        return (min(s[0] for s in stops), max(s[1] for s in stops))

    return PathInput("EQP-03", [
        HopSeries("COL-01", "collector", beats(5, until, col_stop)),
        HopSeries("EQP-03", "equipment", beats(5, until, merged(eq_all))),
        HopSeries("LINK-03", "link", beats(10, until, merged(link_all))),
    ], sorted({r[0] for r in beats(1, until, merged(eq_all))}), at(5))


def judge(inp, t):
    return judge_path(inp, at(t), R, 5.0, 3600.0, "BRONZE")


def test_격자는_첫_적재시각부터_5초_간격이고_판정시각이_격자밖이면_끝에_더한다():
    assert grid(at(5), at(20), 5, 3600) == [at(5), at(10), at(15), at(20)]
    assert grid(at(5), at(22), 5, 3600)[-1] == at(22)
    assert grid(at(5), at(100), 5, 20)[0] == at(80)  # 창 20초


def test_관측_시리즈는_그_주기까지_적재된_행의_최대_수신시각():
    h = HopSeries("X", "equipment", [(at(10), at(8), 5.0), (at(5), at(3), 5.0), (at(15), at(14), 5.0)])
    assert h.at(at(4)) == (None, None)
    assert h.at(at(10)) == (at(8), 5.0)
    assert h.at(at(100)) == (at(14), 5.0)


def test_정상이면_원인_없음_모든_구간_ok():
    r = judge(path(), 100)
    assert (r.diagnosis.hop_id, r.diagnosis.state) == (None, OK)
    assert worst_state(r.hops) == OK
    assert [h.hop_kind for h in r.hops] == ["equipment", "link", "collector", "stage"]


def test_장비PC_끊김은_장비를_짚는다():
    r = judge(path(eq_stop=(60, 150)), 100)
    assert (r.diagnosis.hop_id, r.diagnosis.state) == ("EQP-03", DOWN)
    assert r.owner == "설비 담당"


def test_통신_끊김은_설비가_같이_조용해도_통신을_짚는다():
    r = judge(path(link_stop=(60, 150)), 120)
    assert (r.diagnosis.hop_id, r.diagnosis.state) == ("LINK-03", DOWN)
    assert r.owner == "네트워크 담당"


def test_통신_끊김_초기에는_확인중으로_알림을_미룬다():
    states = [judge(path(link_stop=(60, 150)), t).diagnosis.state for t in range(70, 100, 5)]
    assert PENDING in states or DELAYED in states  # 설비(5초)가 먼저 늦어 보이는 구간은 확인 중 또는 통신 지연


def test_수집기_끊김은_수집기를_짚는다():
    r = judge(path(col_stop=(60, 150)), 100)
    assert (r.diagnosis.hop_id, r.diagnosis.state) == ("COL-01", DOWN)


def test_복구는_연속_2회_정상이어야_정상으로_돌아온다():
    inp = path(eq_stop=(60, 100))
    assert judge(inp, 95).diagnosis.state == DOWN
    eqp = [next(h.state for h in judge(inp, t).hops if h.hop_id == "EQP-03") for t in (105, 110)]
    assert eqp == [DOWN, OK]  # 첫 정상 주기에는 아직 끊김, 두 번째에 정상(FMC-F001-AC3)
    assert judge(inp, 120).diagnosis.hop_id is None


def test_마지막_수신_시각과_경과는_실제_수신_기준():
    r = judge(path(link_stop=(60, 150)), 120)
    link = next(h for h in r.hops if h.hop_id == "LINK-03")
    assert link.last_seen == at(50) and link.gap_s == 70.0 and link.expected_s == 10
