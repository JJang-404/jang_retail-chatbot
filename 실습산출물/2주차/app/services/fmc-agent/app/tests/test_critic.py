"""critic 되돌림 — F1 원인 구간·시각 대조(FMC-F003-AC2), F2 SQL·숫자, F3 인용, 상한 2회 처리."""

from __future__ import annotations

from app.agents.critic import MAX_LOOPS, check_f1, check_f2, check_f3
from app.agents.diag import diagnosis_text, key_facts, path_lines
from app.tests.conftest import answer_of, collect, done_of, make_deps
from app.tests.fakes import CHUNKS, PATHS, ScriptedLLM, router_json

GOOD_F1 = "- 조치: 네트워크 담당 — LINK-03 스위치 포트·케이블 점검"


def f1_state(path: dict, draft: str, alerts: list | None = None) -> dict:
    tz = "Asia/Seoul"
    kf = key_facts(path, tz)
    code = "\n".join(path_lines(kf, alerts or [], tz)) + "\n"
    return {"draft": draft, "streamed": code, "messages": [],
            "facts": {"mode": "path", "path": path, "key": kf, "alerts": alerts or [], "code": code}}


async def test_f1_wrong_cause_hop_rolled_back_then_passes():
    llm = ScriptedLLM({"diag": ["- 원인: COL-01 수집기 — 수집 서버 담당 점검", GOOD_F1]})
    events = await collect(make_deps(llm), "EQP-03 데이터가 안 들어와요")
    done = done_of(events)
    assert done["route"] == ["router", "diag_agent", "critic", "diag_agent", "critic", "responder"]
    assert answer_of(events).strip().endswith(GOOD_F1) and done["needs_review"] is False
    # 되돌림 때 워커가 받은 지시에 문제 목록이 들어감(FMC-F003-AC2)
    assert "원인 구간을 ['COL-01'] 로 씀" in str(llm.calls[-1]["messages"][-1].content)


async def test_f1_two_rollbacks_replaced_by_code_action():
    llm = ScriptedLLM({"diag": "- 원인: COL-01 수집기 점검"})
    from app.tests.fakes import FakeToolBox
    tools = FakeToolBox()
    events = await collect(make_deps(llm, tools), "EQP-03 데이터가 안 들어와요")
    done = done_of(events)
    assert done["route"].count("diag_agent") == 1 + MAX_LOOPS and done["route"][-1] == "responder"
    answer = answer_of(events)
    assert "LINK-03" in answer and "09:13:15" in answer and "네트워크 담당" in answer
    assert "원인: COL-01" not in answer and answer.rstrip().endswith("- 조치: 네트워크 담당 — LINK-03(통신) 점검")
    assert tools.names().count("get_path_status") == 1  # 도구는 1회 이상(되돌림 때는 결과 재사용)


def test_check_f1_rules():
    path = PATHS["EQP-03"]
    kf = key_facts(path, "Asia/Seoul")
    assert kf["cause_hop"] == "LINK-03" and kf["last_seen"] == "09:13:15" and kf["owner"] == "네트워크 담당"
    assert check_f1(f1_state(path, GOOD_F1), "Asia/Seoul") == []
    issues = check_f1(f1_state(path, "- 조치: LINK-09 점검, 09:13:16 이후 재확인"), "Asia/Seoul")
    assert any("LINK-09" in i for i in issues) and any("09:13:16" in i for i in issues)
    assert "LINK-03" in diagnosis_text(kf) and "네트워크 담당" in diagnosis_text(kf)


def test_check_f2_rules():
    sql = "SELECT COUNT(*) FROM ops.alert LIMIT 1000"
    facts = {"sql": sql, "result": {"columns": ["count"], "rows": [[3]]}}
    ok = f"알람은 3건입니다.\n\n조회 결과(1행):\ncount\n3\n\n실행한 SQL:\n{sql}"
    assert check_f2({"facts": facts, "draft": ok, "messages": []}) == []
    bad = f"알람은 5건입니다.\n\n실행한 SQL:\n{sql}"
    assert any("5" in i for i in check_f2({"facts": facts, "draft": bad, "messages": []}))
    assert any("SQL" in i for i in check_f2({"facts": facts, "draft": "알람은 3건입니다.", "messages": []}))


async def test_f2_number_mismatch_rolled_back_explanation_only():
    llm = ScriptedLLM({"router": router_json("F2"), "explain": ["- 답: 알람 7건", "- 답: 알람 3건"]})
    from app.tests.fakes import FakeExecutor
    executor = FakeExecutor()
    events = await collect(make_deps(llm, executor=executor), "EQP-03 알람 몇 건?")
    done = done_of(events)
    assert done["route"] == ["router", "nl2sql_agent", "critic", "nl2sql_agent", "critic", "responder"]
    assert len(executor.calls) == 1 and llm.roles().count("sqlgen") == 1  # 되돌림은 설명만 다시
    assert done["sql"] in answer_of(events) and "3건" in answer_of(events)


def test_check_f3_rules():
    hits = CHUNKS
    assert check_f3({"retrieved": hits, "draft": "S6F11 은 이벤트 보고 메시지입니다 [PUB-PDF-CE#c3]."}) == []
    issues = check_f3({"retrieved": hits, "draft": "S9F9 는 오류 메시지입니다 [PUB-X#c1]. 인용 없는 긴 문장이 여기에 있습니다."})
    assert any("PUB-X#c1" in i for i in issues) and any("S9F9" in i for i in issues) and any("인용 없는" in i for i in issues)


async def test_f3_uncited_twice_needs_review():
    llm = ScriptedLLM({"router": router_json("F3"), "faq": "S6F11 은 이벤트 보고 메시지입니다."})
    events = await collect(make_deps(llm), "S6F11이 뭐예요?")
    done = done_of(events)
    assert done["needs_review"] is True and done["route"].count("faq_agent") == 1 + MAX_LOOPS
    assert "확인 필요:" in answer_of(events)
