"""SSE — (출처: 리테일 agent-orchestrator test_sse.py 복사 후 FMC 질문으로 교체, J-6) HTTP 엔드포인트의 이벤트 순서(agent → citation → token → done), 형식, 400, 타임아웃, recursion_limit."""

from __future__ import annotations

import json
import uuid

import httpx

from app.api import create_app
from app.tests.conftest import collect, make_deps
from app.tests.fakes import ScriptedLLM, router_json


def parse_sse(raw: str) -> list[tuple[str, dict]]:
    out = []
    for block in raw.replace("\r\n", "\n").split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln and not ln.startswith(":")]
        if not lines:
            continue
        event = next(ln[len("event:"):].strip() for ln in lines if ln.startswith("event:"))
        data = "".join(ln[len("data:"):].strip() for ln in lines if ln.startswith("data:"))
        out.append((event, json.loads(data)))
    return out


async def _post(deps, body: dict, headers: dict | None = None) -> httpx.Response:
    app = create_app(deps)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/v1/agent/stream", json=body, headers=headers or {})


async def test_sse_event_order_and_format():
    deps = make_deps(ScriptedLLM({"router": router_json("F3")}))
    body = {"conversation_id": str(uuid.uuid4()), "message": "S6F11이 뭐예요?", "mode": "operator"}
    resp = await _post(deps, body, {"X-Request-Id": "req-sse-1"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["x-request-id"] == "req-sse-1"
    events = parse_sse(resp.text)
    assert all(name == data["type"] for name, data in events)  # event 이름 = data.type
    types = [name for name, _ in events]
    assert types[0] == "agent" and events[0][1] == {"type": "agent", "node": "router", "status": "start"}
    assert types[-1] == "done"
    first_token = types.index("token")
    citations = [i for i, t in enumerate(types) if t == "citation"]
    assert citations and max(citations) < first_token  # citation → token
    assert "done" not in types[:-1] and "error" not in types
    done = events[-1][1]
    assert done["route"] == ["router", "faq_agent", "critic", "responder"] and done["simulated"] is True
    assert done["latency_ms"]["ttft"] <= done["latency_ms"]["total"]
    # 노드 start/end 쌍
    starts = [d["node"] for n, d in events if n == "agent" and d["status"] == "start"]
    ends = [d["node"] for n, d in events if n == "agent" and d["status"] == "end"]
    assert starts == ends == done["route"]


async def test_bad_request_returns_400_error_schema():
    resp = await _post(make_deps(), {"conversation_id": "not-uuid", "message": "", "mode": "admin"},
                       {"X-Request-Id": "req-bad"})
    assert resp.status_code == 400
    data = resp.json()
    assert data["code"] == "BAD_REQUEST" and data["request_id"] == "req-bad" and "message" in data


async def test_healthz():
    app = create_app(make_deps())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/healthz")
    assert resp.status_code == 200 and resp.json()["status"] == "ok"


async def test_request_timeout_emits_error_event():
    deps = make_deps(ScriptedLLM(delay_s=2.0), request_timeout_s=0.3)
    events = await collect(deps, "EQP-03 데이터가 안 들어와요")
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "UPSTREAM_TIMEOUT" and events[-1]["request_id"] == "req-test-1"
    assert not any(e["type"] == "done" for e in events)


async def test_recursion_limit_emits_internal_error():
    deps = make_deps(ScriptedLLM({"router": router_json("F1"), "diag": "COL-01 문제"}), recursion_limit=3)
    events = await collect(deps, "EQP-03 데이터가 안 들어와요")
    assert events[-1]["type"] == "error" and events[-1]["code"] == "INTERNAL"


async def test_unverified_worker_tokens_not_streamed():
    # 거절된 첫 초안의 표식은 messages 모드로 흘러도 SSE token 으로 나가지 않는다
    llm = ScriptedLLM({"router": router_json("F1"),
                       "diag": ["- 원인: REJECTED_DRAFT COL-01", "- 조치: 네트워크 담당 — LINK-03 점검"]})
    events = await collect(make_deps(llm), "EQP-03 데이터가 안 들어와요")
    streamed = "".join(e.get("text", "") for e in events if e["type"] == "token")
    assert "REJECTED_DRAFT" not in streamed and "LINK-03" in streamed


async def test_alias_path_agent_stream():
    body = {"conversation_id": str(uuid.uuid4()), "message": "EQP-03 데이터가 안 들어와요", "mode": "operator"}
    app = create_app(make_deps(ScriptedLLM({"router": router_json("F1")})))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/agent/stream", json=body)
    events = parse_sse(resp.text)
    assert resp.status_code == 200 and events[-1][1]["route"] == ["router", "diag_agent", "critic", "responder"]
    assert {e[1]["source_type"] for e in events if e[0] == "citation"} == {"path_status", "alert"}
