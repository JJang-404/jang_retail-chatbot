"""상태 전이 알람(FMC-F001-AC4) — 5항목(설비·구간·이전·이후·시각)이 늘 칼럼으로 나온다(G-7 수정)."""

from datetime import datetime, timezone

from fmc_data.alerts import AlertRecorder, transition_rows
from fmc_data.judge import DELAYED, DOWN, OK, PENDING, Diagnosis

T = datetime(2026, 1, 5, tzinfo=timezone.utc)
L = {"LINK-03": "통신", "COL-01": "수집기"}


def d(hop, st):
    return Diagnosis("EQP-03", hop, st, f"msg {hop} {st}")


def test_정상에서_이상으로_한_행():
    rows = transition_rows(T, "EQP-03", (None, OK), d("LINK-03", DOWN), L)
    assert [(r["hop_id"], r["from_state"], r["to_state"]) for r in rows] == [("LINK-03", OK, DOWN)]
    assert rows[0]["at_ts"] == T and rows[0]["equipment_id"] == "EQP-03"


def test_같은_구간의_상태_변화는_한_행():
    rows = transition_rows(T, "EQP-03", ("LINK-03", DELAYED), d("LINK-03", DOWN), L)
    assert [(r["hop_id"], r["from_state"], r["to_state"]) for r in rows] == [("LINK-03", DELAYED, DOWN)]


def test_복귀도_구간을_비우지_않고_상태값만_쓴다():
    rows = transition_rows(T, "EQP-03", ("LINK-03", DOWN), d(None, OK), L)
    assert [(r["hop_id"], r["from_state"], r["to_state"]) for r in rows] == [("LINK-03", DOWN, OK)]
    assert "정상으로 돌아옴" in rows[0]["message"]


def test_원인_구간이_바뀌면_해제와_새_원인_두_행():
    rows = transition_rows(T, "EQP-03", ("LINK-03", DOWN), d("COL-01", DOWN), L)
    assert [(r["hop_id"], r["from_state"], r["to_state"]) for r in rows] == [("LINK-03", DOWN, OK), ("COL-01", OK, DOWN)]


def test_확인중이거나_그대로면_기록하지_않는다():
    assert transition_rows(T, "EQP-03", (None, OK), d(None, PENDING), L) == []
    assert transition_rows(T, "EQP-03", ("LINK-03", DOWN), d("LINK-03", DOWN), L) == []


def test_기록기는_설비별로_마지막_판정을_기억한다():
    rec = AlertRecorder()
    assert len(rec.observe(T, "EQP-03", d("LINK-03", DOWN), L)) == 1
    assert rec.observe(T, "EQP-03", d("LINK-03", DOWN), L) == []
    assert rec.observe(T, "EQP-03", d(None, PENDING), L) == []
    assert [r["to_state"] for r in rec.observe(T, "EQP-03", d(None, OK), L)] == [OK]
