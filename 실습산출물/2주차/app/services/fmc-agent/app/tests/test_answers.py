"""W1-P3-06-H 답변 개선 — 첫 token·사실 일치·현장 문체·답할 수 없는 F2·실시간 데이터 도구·simulated·설정 기본값.

| 고친 것 | 시험 |
|---|---|
| 1 첫 token | test_s1_code_line_streamed_before_llm · test_s2_sql_line_streamed_before_explain |
| 2 사실 | test_s1_no_cause_lists_last_seen_verbatim · test_f1_fact_mismatch_falls_back_without_loop |
| 3 문체 | test_banned_phrases_rejected · test_f1_banned_phrase_falls_back · test_s1_answer_plain_bullets_within_350 · test_prompts_plain_style |
| 4 F2 범위 | test_s2_step_alarm_yesterday_clarifies_without_sql · test_out_of_range_date_refuses · test_today_in_range_runs_sql · test_requested_dates |
| 5 실시간 데이터 | test_new_tool_http_paths · test_value_question_uses_value_alerts_and_trend · test_korean_equipment_number_picks_eqp · test_simulated_true_on_all_routes |
| 6 설정 | test_pg_host_default_is_fmc |
"""

from __future__ import annotations

import datetime as dt
import json
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.agents.diag import SYSTEM_PROMPT as DIAG_PROMPT
from app.agents.faq import SYSTEM_PROMPT as FAQ_PROMPT
from app.agents.nl2sql import scope
from app.agents.nl2sql.agent import EXPLAIN_PROMPT
from app.agents.nl2sql.checker import validate_sql
from app.agents.style import F1_MAX_CHARS, banned_phrases
from app.config import Settings
from app.tests.conftest import answer_of, collect, done_of, make_deps
from app.tests.fakes import TREND, VALUE_ALERT, FakeExecutor, FakeToolBox, ScriptedLLM, router_json
from app.tools.toolbox import HttpToolBox

TZ = "Asia/Seoul"


def _first_token_index(events: list[dict]) -> int:
    return next(i for i, e in enumerate(events) if e["type"] == "token")


def _critic_start_index(events: list[dict]) -> int:
    return next(i for i, e in enumerate(events) if e == {"type": "agent", "node": "critic", "status": "start"})


# --------------------------------------------------------------------------- 1 첫 token
async def test_s1_code_line_streamed_before_llm():
    llm = ScriptedLLM(delay_s=0.5)  # 워커 LLM 0.5초
    events = await collect(make_deps(llm), "3번 설비 데이터가 안 와요")
    done = done_of(events)
    first = _first_token_index(events)
    early = "".join(e["text"] for e in events[first:_critic_start_index(events)] if e["type"] == "token")
    # critic 전에 코드 진단 줄(장비·구간·상태·마지막 수신·근거)이 이미 나감
    assert early.startswith("- 상태: EQP-03 LINK-03(통신) 끊김 — 네트워크 담당")
    assert "09:13:15" in early and "근거:" in early
    assert max(i for i, e in enumerate(events) if e["type"] == "citation") < first  # citation → token
    assert llm.roles() == ["diag"]  # 빠른 길: router LLM 0회
    assert done["latency_ms"]["ttft"] < 300 <= done["latency_ms"]["total"]


async def test_s2_sql_line_streamed_before_explain():
    llm = ScriptedLLM({"router": router_json("F2")}, delay_s=0.3)  # router·sqlgen·explain 각 0.3초
    events = await collect(make_deps(llm), "EQP-03 알람 몇 건이에요?")
    done = done_of(events)
    first = _first_token_index(events)
    early = "".join(e["text"] for e in events[first:_critic_start_index(events)] if e["type"] == "token")
    assert early == f"- 실행한 SQL: {done['sql']}\n- 결과: 1행\n"
    assert done["latency_ms"]["total"] - done["latency_ms"]["ttft"] >= 250  # 설명 LLM 은 첫 token 뒤
    answer = answer_of(events)
    assert answer.count(done["sql"]) == 1 and "- 답: EQP-03 알람 3건" in answer


# --------------------------------------------------------------------------- 2 사실
async def test_s1_no_cause_lists_last_seen_verbatim():
    # E2E F-4: 원인 없음(모두 정상)인데 "수신 시각 기록되지 않음"이라 답한 문제
    llm = ScriptedLLM({"diag": "- 확인: 수집기 구간 마지막 수신 시각은 기록되지 않음"})
    events = await collect(make_deps(llm), "EQP-07 데이터가 안 와요")
    answer = answer_of(events)
    assert "- 상태: EQP-07 수집 경로 정상 — 원인 구간 없음" in answer
    assert "EQP-07 09:06:58 · LINK-07 09:06:59" in answer  # 도구의 last_seen 그대로(KST)
    assert "기록되지" not in answer and answer.rstrip().endswith("- 조치: 없음 — 수집 정상. 화면에 값이 없으면 설비·조회 시간 확인")


@pytest.mark.parametrize("bad", [
    "- 조치: 09:20:00 이후 네트워크 담당 재확인",  # 도구에 없는 시각
    "- 조치: 네트워크 담당 — 30분 안에 LINK-03 점검",  # 도구에 없는 숫자
    "- 확인: LINK-03 마지막 수신 정보가 없음",  # 시각이 있는데 '없음'
    "- 조치: 모든 구간 정상 — 조치 없음",  # 원인 있는데 정상이라 함
])
async def test_f1_fact_mismatch_falls_back_without_loop(bad):
    llm = ScriptedLLM({"diag": bad})
    events = await collect(make_deps(llm), "EQP-03 데이터가 안 들어와요")
    done = done_of(events)
    assert done["route"] == ["router", "diag_agent", "critic", "responder"]  # 되돌림 없이 바로 코드 문장
    assert answer_of(events).rstrip().endswith("- 조치: 네트워크 담당 — LINK-03(통신) 점검")
    assert bad not in answer_of(events)


async def test_f1_tool_numbers_and_times_pass():
    # 도구 값의 반올림 표기·코드 줄의 시각을 그대로 쓴 조치 줄은 통과
    llm = ScriptedLLM({"diag": "- 조치: 네트워크 담당 — LINK-03 점검(09:13:15 이후 90초 무신호)"})
    events = await collect(make_deps(llm), "EQP-03 데이터가 안 들어와요")
    assert "90초 무신호" in answer_of(events)


# --------------------------------------------------------------------------- 3 문체
@pytest.mark.parametrize("text", [
    "담당자님께서는 통신 구간을 확인하시기 바랍니다.",
    "네트워크 담당에게 문의해 주시면 됩니다.",
    "도움이 되셨길 바랍니다. 궁금한 점은 언제든지 물어보세요.",
    "저는 AI 어시스턴트로서 말씀드리면 정상입니다.",
    "안녕하세요! 확인 감사합니다.",
    "물론 LINK-03 점검이 필요합니다.",
])
def test_banned_phrases_rejected(text):
    assert banned_phrases(text), text


def test_plain_phrases_allowed():
    for ok in ["- 조치: 네트워크 담당 — LINK-03 스위치 포트·케이블 점검", "- 상태: EQP-03 수집 경로 정상 — 원인 구간 없음",
               "- 답: EQP-03 알람 6건", "- 뜻: 설비가 이벤트를 호스트에 보고하는 메시지 [PUB-PDF-CE#c3]", "통제가 필요함"]:
        assert banned_phrases(ok) == [], ok


async def test_f1_banned_phrase_falls_back():
    llm = ScriptedLLM({"diag": "- 조치: 네트워크 담당자님께서는 LINK-03 확인하시기 바랍니다"})
    events = await collect(make_deps(llm), "EQP-03 데이터가 안 들어와요")
    answer = answer_of(events)
    assert banned_phrases(answer) == [] and "담당자님" not in answer


@pytest.mark.parametrize("question", ["3번 설비 데이터가 안 와요", "EQP-07 데이터가 안 들어와요"])
async def test_s1_answer_plain_bullets_within_350(question):
    events = await collect(make_deps(), question)
    answer = answer_of(events).strip()
    lines = [ln for ln in answer.splitlines() if ln.strip()]
    assert len(answer) <= F1_MAX_CHARS and 3 <= len(lines) <= 6
    assert all(ln.startswith("- ") for ln in lines) and banned_phrases(answer) == []


async def test_f2_f3_banned_phrase_rolled_back():
    llm = ScriptedLLM({"router": router_json("F2"), "explain": ["- 답: 알람 3건입니다. 도움이 되셨길 바랍니다", "- 답: 알람 3건"]})
    events = await collect(make_deps(llm), "EQP-03 알람 몇 건?")
    assert done_of(events)["route"].count("nl2sql_agent") == 2 and "도움이" not in answer_of(events)


def test_prompts_plain_style():
    for prompt in (DIAG_PROMPT, EXPLAIN_PROMPT, FAQ_PROMPT):
        assert "개조식" in prompt and "합니다체" not in prompt and banned_phrases(prompt.split("[문체")[0]) == []


# --------------------------------------------------------------------------- 4 F2 범위
def _coverage_today(sql: str) -> dict:
    """데이터가 오늘(KST)만 있는 DB 흉내 — 범위 확인 고정 SQL 에만 날짜를 돌려준다."""
    if "GROUP BY 1" in sql and "first_ts" in sql:
        today = dt.datetime.now(ZoneInfo(TZ)).date().isoformat()
        return {"columns": ["d", "first_ts", "last_ts"], "rows": [
            ["2026-01-05", "2026-01-05T00:00:00+00:00", "2026-01-05T00:06:50+00:00"],
            [today, f"{today}T12:46:17+00:00", f"{today}T13:25:42+00:00"]], "row_count": 2, "truncated": False}
    return {"columns": ["count"], "rows": [[3]], "row_count": 1, "truncated": False}


async def test_s2_step_alarm_yesterday_clarifies_without_sql():
    llm = ScriptedLLM({"router": router_json("F2")})
    executor = FakeExecutor(_coverage_today)
    events = await collect(make_deps(llm, executor=executor), "어제 Step5 알람이 몇 건이에요?")
    done = done_of(events)
    assert done["route"] == ["router", "nl2sql_agent", "responder"]
    assert done["sql"] is None and len(done["clarify"]["options"]) == 2
    assert llm.roles() == ["router"]  # SQL 생성 LLM 0회 — 실패하는 SQL 없음
    assert executor.calls == [scope.COVERAGE_SQL["ops.alert"]]  # 범위 확인 고정 SQL 1회만
    answer = answer_of(events)
    assert "- 답 못 함: ops.alert 는 경로 알람만 담고 Step·센서 칼럼이 없다" in answer
    assert "어제(" in answer and "데이터 없음" in answer and "오늘 경로 알람 건수" in answer
    assert banned_phrases(answer) == []


def test_coverage_sql_passes_checker():
    for sql in scope.COVERAGE_SQL.values():
        assert validate_sql(sql)["ok"], sql


async def test_out_of_range_date_refuses():
    llm = ScriptedLLM({"router": router_json("F2")})
    executor = FakeExecutor(_coverage_today)
    events = await collect(make_deps(llm, executor=executor), "어제 EQP-03 알람 몇 건이에요?")
    done = done_of(events)
    assert done["refusal"]["kind"] == "no_evidence" and "어제" in done["refusal"]["reason"]
    assert done["sql"] is None and llm.roles() == ["router"] and len(executor.calls) == 1


async def test_today_in_range_runs_sql():
    llm = ScriptedLLM({"router": router_json("F2")})
    executor = FakeExecutor(_coverage_today)
    events = await collect(make_deps(llm, executor=executor), "오늘 EQP-03 알람 몇 건이에요?")
    done = done_of(events)
    assert done["sql"] and done["refusal"] is None and llm.roles() == ["router", "sqlgen", "explain"]


async def test_step_alarm_without_date_clarifies_no_db():
    executor = FakeExecutor(_coverage_today)
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F2")}), executor=executor), "Step5 알람 몇 건?")
    assert len(done_of(events)["clarify"]["options"]) == 2 and executor.calls == []


def test_requested_dates():
    today = dt.date(2026, 11, 27)
    assert scope.requested_dates("어제 알람", today) == ("어제", [dt.date(2026, 11, 26)])
    assert scope.requested_dates("그제 알람", today)[1] == [dt.date(2026, 11, 25)]
    assert scope.requested_dates("3일 전 알람", today)[1] == [dt.date(2026, 11, 24)]
    assert scope.requested_dates("2026-01-05 알람", today)[1] == [dt.date(2026, 1, 5)]
    assert scope.requested_dates("1월 5일 알람", today)[1] == [dt.date(2026, 1, 5)]
    assert len(scope.requested_dates("지난주 알람", today)[1]) == 7
    assert scope.requested_dates("EQP-03 알람 몇 건", today) is None


# --------------------------------------------------------------------------- 5 실시간 데이터
async def test_new_tool_http_paths():
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request):
        seen.append(req)
        if req.url.path == "/api/fmc/line/summary":
            return httpx.Response(200, json={"equipment_total": 8, "simulated": True})
        if req.url.path == "/api/fmc/equipment":
            return httpx.Response(200, json={"items": [], "simulated": True})
        if req.url.path == "/api/fmc/equipment/EQP-05/trend":
            return httpx.Response(200, json=TREND)
        return httpx.Response(404)

    box = HttpToolBox(httpx.AsyncClient(transport=httpx.MockTransport(handler)), "http://fmc-data:8082", "http://r:8001")
    assert (await box.get_line_summary())["equipment_total"] == 8
    assert (await box.list_equipment())["items"] == []
    assert (await box.get_trend("EQP-05", 1004, wafers=20))["sensor_name"] == "HTR_PV"
    assert dict(seen[2].url.params) == {"svid": "1004", "wafers": "20"}
    assert (await box.get_trend("bad id", 1004))["error"]["code"] == "BAD_INPUT" and len(seen) == 3


async def test_value_question_uses_value_alerts_and_trend():
    tools = FakeToolBox(value_alerts=[VALUE_ALERT])
    llm = ScriptedLLM({"router": router_json("F1"), "diag": "- 조치: 권장 조치대로 EQP-05 히터 점검"})
    events = await collect(make_deps(llm, tools), "지금 값 이상 있는 설비 있어요?")
    done = done_of(events)
    answer = answer_of(events)
    assert done["route"][:2] == ["router", "diag_agent"] and done["simulated"] is True
    assert {"get_line_summary", "list_alerts", "get_trend"} <= set(tools.names())
    assert "get_path_status" not in tools.names()
    # 값 이상 7항목(장비·분류·센서·값·기대값·규칙·권장 조치) — 도구 값 그대로
    for part in ("EQP-05", "히터 열화", "HTR_PV", "352.4", "349.8", "sigma5_single", "히터 출력·열전대 점검"):
        assert part in answer, part
    assert "3σ 이탈 1매" in answer
    assert {c["id"] for c in events if c["type"] == "citation"} == {"alert#31"}  # token 전에 알 수 있는 근거만 citation
    assert "3σ 이탈 1매" in answer and "웨이퍼 120매" in answer  # 느린 도구 결과는 줄로 이어서 나감


async def test_value_question_none():
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F1"), "diag": "- 조치: 없음"})),
                           "값 이상 알람 있어요?")
    assert "- 값 이상 알람: 0건\n- 판정: 웨이퍼 120매 중 알람 0매 (판정 09:14:45)" in answer_of(events)


async def test_value_alert_lines_sent_before_slow_summary():
    # /line/summary 가 느려도(실측 5~7초) 값 이상 알람 줄은 /alerts 직후 먼저 나간다
    import asyncio as _asyncio
    tools = FakeToolBox(value_alerts=[VALUE_ALERT])
    slow = tools.get_line_summary

    async def slow_summary():
        await _asyncio.sleep(0.4)
        return await slow()

    tools.get_line_summary = slow_summary
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F1"), "diag": "- 조치: 없음"}), tools),
                           "값 이상 알람 있어요?")
    done = done_of(events)
    assert done["latency_ms"]["ttft"] < 300 <= done["latency_ms"]["total"]
    tokens = [e["text"] for e in events if e["type"] == "token"]
    assert "".join(tokens).startswith("- 값 이상 알람: 1건")
    types = [e["type"] for e in events]
    assert max(i for i, t in enumerate(types) if t == "citation") < types.index("token")  # citation → token 유지


async def test_korean_equipment_number_picks_eqp():
    tools = FakeToolBox()
    await collect(make_deps(tools=tools), "3번 설비 데이터가 안 와요")
    assert ("get_path_status", {"equipment_id": "EQP-03"}) in tools.calls


@pytest.mark.parametrize("question,scenario", [
    ("EQP-03 알람 몇 건?", "F2"), ("S6F11이 뭐예요?", "F3"), ("알람 테이블 지워 주세요", "F2"),
    ("S9F13이 뭐예요?", "F3"), ("어제 Step5 알람이 몇 건이에요?", "F2"), ("이거 괜찮아?", "F1"),
])
async def test_simulated_true_on_all_routes(question, scenario):
    # E2E F-3: F2 실패·F3·F4 에서 false 였음 → 시뮬레이터 배포(FMC_SIMULATED 기본 1)면 경로와 무관하게 true
    events = await collect(make_deps(ScriptedLLM({"router": router_json(scenario)}), FakeToolBox(top_score=0.5),
                                     FakeExecutor(_coverage_today)), question)
    assert done_of(events)["simulated"] is True
    off = await collect(make_deps(ScriptedLLM({"router": router_json(scenario)}), executor=FakeExecutor(_coverage_today),
                                  simulated_data=False), question)
    assert done_of(off)["simulated"] is False


# --------------------------------------------------------------------------- 6 설정
def test_pg_host_default_is_fmc(monkeypatch):
    monkeypatch.delenv("NL2SQL_PG_HOST", raising=False)
    assert Settings.from_env().pg_host == "postgresql.fmc-store.svc.cluster.local"
    assert "postgres.data" not in Settings().pg_host
    assert json.dumps(Settings.from_env().simulated_data) == "true"


# --------------------------------------------------------------------------- 실연동에서 찾아 고친 것(:18000 1회차)
async def test_ok_path_invented_action_falls_back():
    # 경로 정상인데 LLM 이 '모니터링 강화·COL-01 재확인' 같은 조치를 만든 경우 → 코드 '조치: 없음'
    llm = ScriptedLLM({"diag": "- 조치: 수집 경로 모니터링 강화, LINK-07 상태 재확인 필요"})
    events = await collect(make_deps(llm), "EQP-07 데이터가 안 와요")
    assert answer_of(events).rstrip().endswith("- 조치: 없음 — 수집 정상. 화면에 값이 없으면 설비·조회 시간 확인")


def test_f3_bullet_line_with_two_sentences_one_citation():
    from app.agents.critic import check_f3
    from app.tests.fakes import CHUNKS
    draft = ("- 뜻: S6F11 은 이벤트 보고 메시지다. 호스트는 S6F12 로 응답한다.[PUB-PDF-CE#c3]\n"
             "- 준비: 먼저 S1F13 으로 통신을 수립한다.[PUB-PDF-CE#c4]")
    assert check_f3({"retrieved": CHUNKS, "draft": draft}) == []
    assert any("인용 없는" in i for i in check_f3({"retrieved": CHUNKS, "draft": draft + "\n- 현장: 인용 없는 긴 줄이 여기에 있음"}))


def test_as_bullets_strips_markdown_bold():
    from app.agents.style import as_bullets
    assert as_bullets("* **뜻**: 이벤트 보고 [A#c1]\n\n1. 둘째 [A#c2]") == "- 뜻: 이벤트 보고 [A#c1]\n- 둘째 [A#c2]"


async def test_value_question_fast_path_without_router_llm():
    llm = ScriptedLLM({"router": router_json("F1", score=0.3), "diag": "- 조치: 없음"})
    events = await collect(make_deps(llm), "지금 값 이상 있는 설비 있어요?")
    assert done_of(events)["route"][:2] == ["router", "diag_agent"] and "router" not in llm.roles()


async def test_value_recovery_rows_not_counted_and_denial_rejected():
    from app.tests.fakes import VALUE_ALERT
    recovered = dict(VALUE_ALERT, alert_id=32, from_state="anomaly", to_state="ok", value_anomaly=None)
    tools = FakeToolBox(value_alerts=[recovered, VALUE_ALERT])
    llm = ScriptedLLM({"router": router_json("F1"), "diag": "- 확인: EQP-05 HTR_PV 추가 점검(기록 없음)"})
    events = await collect(make_deps(llm, tools), "값 이상 알람 있어요?")
    answer = answer_of(events)
    assert "- 값 이상 알람: 1건" in answer and "- - (기대 -)" not in answer
    assert "기록 없음" not in answer and answer.rstrip().endswith("- 조치: 권장 조치대로 해당 설비 점검")


async def test_llm_action_more_than_two_lines_falls_back():
    llm = ScriptedLLM({"router": router_json("F1"), "diag": "- 조치: EQP-05 점검\n- 확인: HTR_PV 추세\n- 조치: 히터 교체"})
    events = await collect(make_deps(llm, FakeToolBox(value_alerts=[VALUE_ALERT])), "값 이상 알람 있어요?")
    assert answer_of(events).rstrip().endswith("- 조치: 권장 조치대로 해당 설비 점검")
