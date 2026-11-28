"""도구 — HTTP 계약(경로·입력 검사·오류 형식)과 도구 오류 처리(error 이벤트·NOT_FOUND·보조 도구 실패)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.tools.toolbox import HttpToolBox
from app.tests.conftest import answer_of, collect, done_of, make_deps
from app.tests.fakes import PATHS, FakeToolBox, ScriptedLLM, router_json


def _box(handler) -> tuple[HttpToolBox, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    return HttpToolBox(client, "http://fmc-data:8082/", "http://retrieval:8001"), seen


async def test_http_paths_and_bodies():
    def handler(req: httpx.Request):
        if req.url.path == "/api/fmc/equipment/EQP-03/path":
            return httpx.Response(200, json=PATHS["EQP-03"])
        if req.url.path == "/api/fmc/alerts":
            return httpx.Response(200, json={"items": [], "simulated": True})
        if req.url.path == "/v1/search/hybrid":
            return httpx.Response(200, json={"hits": [], "top_score": 0.0, "threshold": 0.6, "threshold_passed": False})
        return httpx.Response(404)

    box, seen = _box(handler)
    assert (await box.get_path_status("EQP-03"))["diagnosis"]["hop_id"] == "LINK-03"
    await box.list_alerts(equipment_id="EQP-03", limit=5)
    await box.search_hybrid("S6F11이 뭐예요?", k=5, doc_types=["protocol", "guide"])
    assert dict(seen[1].url.params) == {"equipment_id": "EQP-03", "limit": "5"}
    assert json.loads(seen[2].content) == {"query": "S6F11이 뭐예요?", "k": 5, "doc_types": ["protocol", "guide"]}
    assert all("x-request-id" in r.headers for r in seen)


@pytest.mark.parametrize("call", [
    lambda b: b.get_path_status("eqp 03; DROP"),
    lambda b: b.list_alerts(since="어제"),
    lambda b: b.list_alerts(limit=5000),
    lambda b: b.search_hybrid(""),
    lambda b: b.search_hybrid("x", doc_types=["policy"]),
])
async def test_bad_input_never_calls_http(call):
    box, seen = _box(lambda r: httpx.Response(200, json={}))
    result = await call(box)
    assert result["error"]["code"] == "BAD_INPUT" and seen == []


@pytest.mark.parametrize("response,code", [
    (httpx.Response(503), "UPSTREAM_ERROR"),
    (httpx.Response(404), "NOT_FOUND"),
    (httpx.Response(200, json={"hops": "x"}), "UPSTREAM_ERROR"),
])
async def test_error_format(response, code):
    box, _ = _box(lambda r: response)
    result = await box.get_path_status("EQP-03")
    assert result["error"]["code"] == code and set(result["error"]) == {"code", "message", "retryable"}


async def test_timeout_maps_to_timeout():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    box, _ = _box(handler)
    assert (await box.search_hybrid("S6F11"))["error"]["code"] == "TIMEOUT"


@pytest.mark.parametrize("scenario,question,fail,code", [
    ("F1", "EQP-03 데이터가 안 들어와요", {"get_path_status": "TIMEOUT"}, "UPSTREAM_TIMEOUT"),
    ("F1", "EQP-03 데이터가 안 들어와요", {"get_path_status": "UPSTREAM_ERROR"}, "UPSTREAM_ERROR"),
    ("F3", "S6F11이 뭐예요?", {"search_hybrid": "UPSTREAM_ERROR"}, "UPSTREAM_ERROR"),
])
async def test_tool_failure_becomes_error_event(scenario, question, fail, code):
    llm = ScriptedLLM({"router": router_json(scenario)})
    events = await collect(make_deps(llm, FakeToolBox(fail=fail)), question)
    assert events[-1]["type"] == "error" and events[-1]["code"] == code
    assert events[-1]["request_id"] == "req-test-1" and not [e for e in events if e["type"] == "done"]
    assert llm.roles() in (["router"], [])  # 도구 오류 뒤 워커 LLM 을 부르지 않음(F1 은 빠른 길이라 router LLM 도 0회)


async def test_db_unavailable_becomes_error_event():
    from app.tests.fakes import FakeExecutor

    executor = FakeExecutor(lambda sql: {"error": {"code": "UPSTREAM_ERROR", "message": "접속 실패", "retryable": True}})
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F2")}), executor=executor), "알람 몇 건?")
    assert events[-1]["type"] == "error" and events[-1]["code"] == "UPSTREAM_ERROR"


async def test_unknown_equipment_and_alerts_failure():
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F1")})), "EQP-99 데이터가 안 들어와요")
    assert "EQP-99 설비 없음" in answer_of(events) and done_of(events)["route"][-1] == "responder"
    # 보조 도구(list_alerts) 실패는 진단을 막지 않는다
    tools = FakeToolBox(fail={"list_alerts": "UPSTREAM_ERROR"})
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F1")}), tools), "EQP-03 데이터가 안 들어와요")
    assert done_of(events)["needs_review"] is False and tools.names()[:2] == ["get_path_status", "list_alerts"]
    # 설비 ID 없음 → 라인 현황·설비 8대 조회, 문제 설비 1대(EQP-03)면 그 설비 경로까지 진단(W1-P3-06-H)
    tools = FakeToolBox()
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F1")}), tools), "데이터가 안 들어와요")
    answer = answer_of(events)
    assert tools.names()[:3] == ["get_line_summary", "list_equipment", "get_path_status"]
    assert "문제 설비: EQP-03 끊김(LINK-03)" in answer and "09:13:15" in answer
    # 라인 조회가 모두 실패하면 설비 번호를 묻는다
    tools = FakeToolBox(fail={"get_line_summary": "UPSTREAM_ERROR", "list_equipment": "UPSTREAM_ERROR"})
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F1")}), tools), "데이터가 안 들어와요")
    assert "설비 번호 필요" in answer_of(events)
