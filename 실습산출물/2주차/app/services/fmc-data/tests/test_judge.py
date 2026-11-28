"""판정·진단 순수 함수 — DB 없이 돈다.

출처(J-6 복사): 산출물/services/fmc-tracer/tests/test_judge.py. 수정: import 경로(fmc_tracer → fmc_data)만."""

from datetime import datetime, timedelta, timezone

from fmc_data.judge import DELAYED, DOWN, OK, PENDING, UNKNOWN, HopState, PathSpec, Rules, diagnose, raw_state

R = Rules()
T0 = datetime(2026, 1, 5, tzinfo=timezone.utc)
SPEC = PathSpec("EQP-03", ["EQP-03", "LINK-03", "COL-01", "BRONZE"], "COL-01",
                {"EQP-03": "설비", "LINK-03": "통신", "COL-01": "수집기", "BRONZE": "Bronze 적재"})
EXP = {"EQP-03": 5, "LINK-03": 10, "COL-01": 5, "BRONZE": 5}


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


def test_raw_state_배수_경계():
    assert raw_state(None, 5, R) == UNKNOWN
    assert raw_state(10.0, 5, R) == OK  # 정확히 2배는 아직 정상(초과일 때만)
    assert raw_state(10.1, 5, R) == DELAYED
    assert raw_state(25.0, 5, R) == DELAYED
    assert raw_state(25.1, 5, R) == DOWN


def test_되튐_방지는_연속_k번_정상일_때만_복구():
    h = HopState()
    assert h.update(OK, R) == OK
    assert h.update(DOWN, R) == DOWN
    assert h.update(OK, R) == DOWN  # 1번 정상으론 아직
    assert h.update(OK, R) == OK
    assert h.update(UNKNOWN, R) == OK  # 모름은 상태를 바꾸지 않는다


def _diag(states, last, now):
    return diagnose(SPEC, {**dict.fromkeys(SPEC.path, OK), **states}, last, EXP, now, R)


def test_모두_정상():
    d = _diag({}, {h: at(100) for h in SPEC.path}, at(101))
    assert (d.hop_id, d.state) == (None, OK)


def test_설비_끊김은_설비를_짚는다():
    # 설비는 100초 이후 조용, 통신 linktest는 그 뒤(108초)에도 왔다
    d = _diag({"EQP-03": DELAYED}, {"EQP-03": at(100), "LINK-03": at(108), "COL-01": at(111), "BRONZE": at(110)}, at(111))
    assert (d.hop_id, d.state) == ("EQP-03", DELAYED)
    assert "설비" in d.message and "지연" in d.message


def test_통신_끊김은_설비가_먼저_늦어도_통신을_짚는다():
    # 둘 다 100초에 마지막 소식. 설비(5초)가 먼저 지연으로 보이지만 통신(10초)도 차례를 넘겼다
    last = {"EQP-03": at(100), "LINK-03": at(100.05), "COL-01": at(120), "BRONZE": at(120)}
    assert _diag({"EQP-03": DELAYED}, last, at(114)).state == PENDING  # 통신 차례 전 — 알림 미룸
    d = _diag({"EQP-03": DELAYED}, last, at(120))
    assert (d.hop_id, d.state) == ("LINK-03", DELAYED)  # 상태는 먼저 드러난 쪽(설비)의 것을 넘겨받는다


def test_수집기_끊김은_앞_구간이_다_조용해도_수집기를_짚는다():
    d = _diag({"EQP-03": DOWN, "LINK-03": DOWN, "COL-01": DOWN, "BRONZE": DOWN},
              {h: at(100) for h in SPEC.path}, at(130))
    assert (d.hop_id, d.state) == ("COL-01", DOWN)


def test_수집기_뒤_단계는_수집기까지_정상일_때_가장_앞_단계를_짚는다():
    d = _diag({"BRONZE": DOWN}, {"EQP-03": at(129), "LINK-03": at(125), "COL-01": at(129), "BRONZE": at(100)}, at(130))
    assert (d.hop_id, d.state) == ("BRONZE", DOWN)


def test_last_seen_없이_부르면_신호_방향_기본_규칙만():
    d = diagnose(SPEC, {"EQP-03": DOWN, "LINK-03": DOWN, "COL-01": OK, "BRONZE": OK})
    assert d.hop_id == "LINK-03"  # 조용한 구간 중 가장 수집기 쪽
