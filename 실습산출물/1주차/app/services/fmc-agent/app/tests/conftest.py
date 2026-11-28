"""공용 픽스처 — 가짜 LLM·가짜 도구·가짜 실행기로 그래프를 만들고 SSE 이벤트 목록을 돌려준다(네트워크 없음).

출처: 리테일 agent-orchestrator app/tests/conftest.py 복사 후 수정(J-6).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace

import pytest

from app.agents.common import Deps
from app.agents.nl2sql.catalog import load_catalog
from app.api import AgentRequest, run_stream
from app.config import Settings
from app.graph import build_graph
from app.tests.fakes import FakeExecutor, FakeToolBox, ScriptedLLM

BASE_SETTINGS = Settings(litellm_master_key="test-key-not-real")


def make_deps(llm: ScriptedLLM | None = None, tools: FakeToolBox | None = None,
              executor: FakeExecutor | None = None, **overrides) -> Deps:
    settings = replace(BASE_SETTINGS, **overrides)
    return Deps(settings=settings, llms=llm or ScriptedLLM(), tools=tools or FakeToolBox(),
                executor=executor or FakeExecutor(), catalog=load_catalog(settings.schema_catalog_path))


async def collect(deps: Deps, message: str, history: list | None = None) -> list[dict]:
    """그래프를 실행해 SSE data 페이로드(dict) 목록을 돌려준다. event 이름과 data.type 이 같은지도 확인한다."""
    body = AgentRequest(conversation_id=uuid.uuid4(), message=message, mode="operator", history=history or [])
    events = []
    async for sse in run_stream(build_graph(deps), deps, body, "req-test-1"):
        payload = json.loads(sse["data"])
        assert sse["event"] == payload["type"]
        events.append(payload)
    return events


def done_of(events: list[dict]) -> dict:
    assert events[-1]["type"] == "done", events[-1]
    return events[-1]


def answer_of(events: list[dict]) -> str:
    return "".join(e["text"] for e in events if e["type"] == "token")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """모든 테스트에서 외부 소켓 연결을 막는다 — 단위 테스트가 네트워크 없이 도는지 강제."""
    import socket

    def guard(self, address, *args, **kwargs):
        if isinstance(address, str) or (isinstance(address, tuple) and address and address[0] in ("", None)):
            return _real_connect(self, address, *args, **kwargs)  # 유닉스 소켓(asyncio 내부용)은 허용
        raise RuntimeError(f"단위 테스트에서 네트워크 연결 시도: {address}")

    _real_connect = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket.socket, "connect_ex", guard)
