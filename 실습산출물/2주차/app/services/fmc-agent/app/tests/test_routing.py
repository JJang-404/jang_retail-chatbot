"""라우팅 4경로(F1·F2·F3·되묻기) + 쓰기 요청 → F2 + 임계값 0.6/0.15 + LLM 실패 시 단서어 + 슬롯."""

from __future__ import annotations

import pytest

from app.agents.router import cue_only_scores, decide, guard_scores, parse_router_json, rule_slots
from app.tests.conftest import collect, done_of, make_deps
from app.tests.fakes import ScriptedLLM, router_json


@pytest.mark.parametrize("question,scenario,route", [
    ("EQP-03 데이터가 안 들어와요", "F1", ["router", "diag_agent", "critic", "responder"]),
    ("EQP-03 알람 몇 건이에요?", "F2", ["router", "nl2sql_agent", "critic", "responder"]),
    ("S6F11이 뭐예요?", "F3", ["router", "faq_agent", "critic", "responder"]),
])
async def test_three_worker_paths(question, scenario, route):
    llm = ScriptedLLM({"router": router_json(scenario)})
    events = await collect(make_deps(llm), question)
    done = done_of(events)
    assert done["route"] == route
    routers = [c for c in llm.calls if c["role"] == "router"]
    assert all(c["alias"] == "chat-small" and c["temperature"] == 0.0 for c in routers)
    assert all(c["alias"] == "chat-large" for c in llm.calls if c["role"] != "router")  # 워커는 chat-large
    # F1 + 설비 ID + 단서 F1뿐 → 빠른 길(router LLM 0회, 첫 token 3초 — W1-P3-06-H). 나머지는 router LLM 1회
    assert len(routers) == (0 if scenario == "F1" else 1)


async def test_fast_path_off_uses_router_llm():
    llm = ScriptedLLM({"router": router_json("F1")})
    events = await collect(make_deps(llm, router_fast_path=False), "EQP-03 데이터가 안 들어와요")
    assert done_of(events)["route"][:2] == ["router", "diag_agent"] and llm.roles()[0] == "router"


async def test_unclear_goes_to_clarify_with_two_options():
    llm = ScriptedLLM({"router": router_json("F1", score=0.95)})
    events = await collect(make_deps(llm), "이거 괜찮아?")  # 단서어 없음 → 점수 0 → 되묻기
    done = done_of(events)
    assert done["route"] == ["router", "clarify"]
    assert len(done["clarify"]["options"]) == 2
    assert {"type": "agent", "node": "clarify", "status": "start"} in events
    assert llm.roles() == ["router"]


async def test_write_request_routes_to_f2_without_llm():
    llm = ScriptedLLM()
    events = await collect(make_deps(llm), "알람 기록 지워줘")
    done = done_of(events)
    assert done["route"] == ["router", "nl2sql_agent", "responder"]
    assert done["refusal"]["kind"] == "sql_rejected" and llm.calls == []


@pytest.mark.parametrize("scores,expected", [
    ({"F1": 0.59, "F2": 0.1, "F3": 0.0}, "unclear"),  # 1위 < 0.6
    ({"F1": 0.60, "F2": 0.1, "F3": 0.0}, "F1"),  # 경계 0.6 은 통과
    ({"F1": 0.80, "F2": 0.66, "F3": 0.0}, "unclear"),  # 차 0.14 < 0.15
    ({"F1": 0.80, "F2": 0.65, "F3": 0.0}, "F1"),  # 차 0.15 는 통과
])
def test_thresholds(scores, expected):
    assert decide(scores) == expected


async def test_llm_failure_falls_back_to_cues():
    llm = ScriptedLLM({"router": RuntimeError("게이트웨이 오류")})
    events = await collect(make_deps(llm, router_fast_path=False), "EQP-03 데이터가 안 들어와요")
    assert done_of(events)["route"][:2] == ["router", "diag_agent"]
    assert llm.roles()[:2] == ["router", "router"]  # 1회 재시도 후 단서어
    assert cue_only_scores("통신 메시지 몇 건?")["F1"] == 0.0  # 단서가 여럿이면 0 → 되묻기


def test_guard_and_parse():
    assert parse_router_json('설명 {"scores": {"F1": 2, "F2": "x"}}') == {"F1": 1.0, "F2": 0.0, "F3": 0.0}
    assert parse_router_json("JSON 없음") is None
    adjusted, _ = guard_scores({"F1": 0.9, "F2": 0.1, "F3": 0.0}, "S6F11이 뭐예요?")
    assert decide(adjusted) == "F3"


def test_rule_slots():
    assert rule_slots("3번 설비 데이터가 안 와요")["equipment_id"] == "EQP-03"
    s = rule_slots("eqp-7 LINK-07 s6f11")
    assert s["equipment_id"] == "EQP-07" and s["hop_id"] == "LINK-07" and s["message_ids"] == ["S6F11"]
    assert rule_slots("ops.alert 다 삭제해")["write_intent"] is True
    assert "write_intent" not in rule_slots("마지막 업데이트 시각이 언제야?")
