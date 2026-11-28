"""F3 근거 게이트(FMC-F005-AC2, 2026-11-27 변경) — 번호 질문은 msg_in_top5, 번호 없는 질문은 점수 0.6.
걸리면 LLM 0회·'확인 필요', 통과하면 인용 답변(FMC-F005-AC1)."""

from __future__ import annotations

from app.agents.faq import gate
from app.tests.conftest import answer_of, collect, done_of, make_deps
from app.tests.fakes import CHUNKS, FakeToolBox, ScriptedLLM, router_json


# --- 분기 1: 질문에 메시지 번호가 있음 → msg_in_top5 만 본다(점수 임계 없음, 2026-11-27 정본 변경) ---------------
async def test_msg_query_passes_on_msg_in_top5_even_with_low_score():
    llm = ScriptedLLM({"router": router_json("F3")})
    # 실측처럼 코사인 0.547·서비스 threshold_passed=false 여도 번호가 상위 5개에 있으면 통과
    events = await collect(make_deps(llm, FakeToolBox(top_score=0.547, threshold_passed=False)), "S6F11이 뭐예요?")
    done = done_of(events)
    assert done["refusal"] is None and done["route"] == ["router", "faq_agent", "critic", "responder"]
    assert "faq" in llm.roles()


async def test_msg_query_missing_refuses_without_llm():
    llm = ScriptedLLM({"router": router_json("F3")})
    events = await collect(make_deps(llm, FakeToolBox(top_score=0.541)), "S9F13이 뭐예요?")  # 없는 번호
    done = done_of(events)
    assert done["route"] == ["router", "faq_agent", "responder"]
    assert done["refusal"]["kind"] == "no_evidence" and "G-MSG" in done["refusal"]["reason"] and "S9F13" in done["refusal"]["reason"]
    assert llm.roles() == ["router"]  # 워커 LLM 0회
    assert "확인 필요" in answer_of(events) and not [e for e in events if e["type"] == "citation"]


async def test_msg_query_trusts_service_flag_false():
    llm = ScriptedLLM({"router": router_json("F3")})
    events = await collect(make_deps(llm, FakeToolBox(msg_in_top5=False, top_score=0.9)), "S6F11이 뭐예요?")
    assert done_of(events)["refusal"]["kind"] == "no_evidence" and llm.roles() == ["router"]


async def test_msg_query_without_service_flag_checks_chunks():
    llm = ScriptedLLM({"router": router_json("F3")})
    ok = await collect(make_deps(llm, FakeToolBox(omit_msg_in_top5=True, top_score=0.5)), "S6F11이 뭐예요?")
    assert done_of(ok)["refusal"] is None
    bad = await collect(make_deps(ScriptedLLM({"router": router_json("F3")}), FakeToolBox(omit_msg_in_top5=True)),
                        "S9F13이 뭐예요?")
    assert "top-5 청크 직접 확인" in done_of(bad)["refusal"]["reason"]


# --- 분기 2: 질문에 메시지 번호가 없음 → 최고 점수 < 0.6 이면 거절 ------------------------------------------
async def test_non_msg_query_low_score_refuses_without_llm():
    llm = ScriptedLLM({"router": router_json("F3")})
    events = await collect(make_deps(llm, FakeToolBox(top_score=0.59)), "이벤트 보고 메시지가 뭐예요?")
    done = done_of(events)
    assert done["refusal"]["kind"] == "no_evidence" and "G-SCORE" in done["refusal"]["reason"]
    assert llm.roles() == ["router"]


async def test_non_msg_query_score_passes():
    llm = ScriptedLLM({"router": router_json("F3")})
    events = await collect(make_deps(llm, FakeToolBox(top_score=0.61)), "이벤트 보고 메시지가 뭐예요?")
    assert done_of(events)["refusal"] is None and "faq" in llm.roles()


async def test_pass_gives_cited_answer_with_url():
    llm = ScriptedLLM({"router": router_json("F3")})
    events = await collect(make_deps(llm), "S6F11이 뭐예요?")
    done = done_of(events)
    citations = [e for e in events if e["type"] == "citation"]
    assert done["refusal"] is None and done["route"][-2:] == ["critic", "responder"]
    assert [c["id"] for c in citations] == ["PUB-PDF-CE#c3"] and citations[0]["url"].startswith("https://")
    assert citations[0]["source_type"] == "protocol" and citations[0]["score"] == 0.71
    assert "[PUB-PDF-CE#c3]" in answer_of(events)


async def test_llm_failure_uses_extractive_fallback():
    llm = ScriptedLLM({"router": router_json("F3"), "faq": RuntimeError("timeout")})
    events = await collect(make_deps(llm), "S6F11이 뭐예요?")
    answer = answer_of(events)
    assert "S6F11 Event Report Send" in answer and "[PUB-PDF-CE#c3]" in answer
    assert done_of(events)["needs_review"] is False


def test_gate_boundary():
    result = {"hits": CHUNKS, "top_score": 0.6, "threshold_passed": True}
    assert gate("이벤트 보고가 뭐예요?", result, 0.6)[0] is True  # 0.6 은 통과(< 0.6 만 거절)
    assert gate("이벤트 보고가 뭐예요?", {**result, "top_score": 0.5999}, 0.6)[0] is False
    assert gate("S6F11?", {**result, "top_score": 0.1, "msg_in_top5": True}, 0.6)[0] is True  # 번호 질문은 점수 무관
    assert gate("S6F11?", {**result, "msg_in_top5": False}, 0.6)[0] is False
    assert gate("S6F11?", {"hits": [], "top_score": 0.9}, 0.6)[0] is False  # G0
