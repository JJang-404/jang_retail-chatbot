"""노드 공통부 — 의존성 묶음(Deps), 진행 이벤트, trace 기록, LLM 호출과 폴백 판정.

출처: 리테일 agent-orchestrator app/agents/common.py 복사 후 수정(J-6).
바뀐 점: create_agent 워커 → `call_llm`(도구 없이 메시지 한 번). FMC 는 근거를 코드가 먼저 가져오므로
LLM 에 도구를 묶지 않는다(W1-P3-04 §1). Deps 에 NL2SQL 실행기(executor)·카탈로그를 더했다.

공식 문서 확인(R-4) — 리테일 2026-11-14 확인을 같은 버전(langgraph 1.2.22, langchain-core 1.8.0)으로 다시 쓴다.
- `from langgraph.config import get_stream_writer` — 노드 안에서 custom 스트림에 쓴다(Python 3.11+ async)
  — https://docs.langchain.com/oss/python/langgraph/streaming
- `BaseChatModel.ainvoke(messages)` → AIMessage — https://docs.langchain.com/oss/python/langchain/models
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.config import get_stream_writer

from app.config import Settings
from app.llm import LLMProvider
from app.tools.toolbox import ToolBox
from app.tools.untrusted import UNTRUSTED_RULE

log = logging.getLogger("graph")

# agent.yaml AgentEvent.node enum (FMC 는 clarify 포함)
AGENT_EVENT_NODES = {"router", "diag_agent", "nl2sql_agent", "faq_agent", "critic", "clarify", "responder"}


@dataclass
class Deps:
    settings: Settings
    llms: LLMProvider
    tools: ToolBox
    executor: Any  # app.agents.nl2sql.executor.ReadOnlyExecutor 호환(execute(sql) → dict)
    catalog: dict = field(default_factory=dict)
    stats: dict = field(default_factory=lambda: {"llm_calls": 0, "llm_ok": 0, "tool_calls": 0, "db_calls": 0})


def now_ms() -> int:
    return int(time.time() * 1000)


def emit(event: dict) -> None:
    """custom 스트림에 이벤트를 쓴다(그래프 밖에서 부르면 무시)."""
    try:
        get_stream_writer()(event)
    except Exception:  # 그래프 컨텍스트 밖(단위 테스트에서 노드 직접 호출 등)
        pass


_WORD = re.compile(r"\S+\s*|\s+")


def emit_tokens(text: str) -> None:
    """token 이벤트를 어절 단위로 보낸다(줄바꿈 보존)."""
    for word in _WORD.findall(text or ""):
        emit({"type": "token", "text": word})


def emit_early(citations: list[dict], text: str) -> None:
    """critic 전에 보내는 코드 문장(도구 결과 그대로) — citation 먼저, 그다음 token(계약 순서 citation → token)."""
    for c in citations:
        emit({"type": "citation", **c})
    emit_tokens(text)


def node_start(node: str) -> int:
    if node in AGENT_EVENT_NODES:
        emit({"type": "agent", "node": node, "status": "start"})
    return now_ms()


def trace_entry(node: str, started: int, detail: str) -> list[dict]:
    end = now_ms()
    log.info("node_done", extra={"node": node, "duration_ms": end - started, "detail": detail})
    return [{"node": node, "start_ms": started, "end_ms": end, "detail": detail}]


def last_user_text(state: dict) -> str:
    for msg in reversed(state.get("messages") or []):
        if getattr(msg, "type", "") == "human":
            return content_text(msg)
    return ""


def content_text(msg: BaseMessage | Any) -> str:
    content = getattr(msg, "content", msg)
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # 블록 형식
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content or "")


def critique_block(state: dict) -> str:
    """되돌림 때 워커에 주는 수정 지시: 직전 초안 + 지금까지 나온 문제 전부."""
    critique = state.get("critique") or {}
    if critique.get("passed") is not False:
        return ""
    attempts = state.get("attempts") or []
    issues = list(dict.fromkeys(i for a in attempts for i in a.get("issues", []))) or critique.get("issues") or []
    if not issues:
        return ""
    lines = "\n".join(f"- {i}" for i in issues)
    prev = attempts[-1]["draft"] if attempts else ""
    prev_block = f"\n[직전 초안 — 이것을 고쳐 쓴다]\n{prev}\n" if prev else ""
    return f"\n\n[이전 초안 검수 결과 — 아래 문제가 하나도 남지 않게 다시 작성]{prev_block}[문제 목록]\n{lines}"


@dataclass
class LLMOutcome:
    text: str
    ok: bool
    error: str | None


async def call_llm(deps: Deps, *, alias: str, system_prompt: str, user_content: str, timeout_s: float,
                   temperature: float = 0.0, untrusted_rule: bool = True) -> LLMOutcome:
    """LLM 한 번 호출. 실패(예외·타임아웃·빈 응답)하면 ok=False — 호출한 노드가 코드 폴백한다."""
    model = deps.llms.get(alias, temperature, timeout_s)
    system = f"{system_prompt}\n\n{UNTRUSTED_RULE}" if untrusted_rule else system_prompt
    deps.stats["llm_calls"] += 1
    try:
        resp = await asyncio.wait_for(model.ainvoke([SystemMessage(content=system),
                                                     HumanMessage(content=user_content)]), timeout=timeout_s)
        text = content_text(resp).strip()
        if not text:
            raise ValueError("빈 응답")
        deps.stats["llm_ok"] += 1
        return LLMOutcome(text, True, None)
    except Exception as exc:
        err = f"{type(exc).__name__}: {str(exc)[:160]}"
        log.warning("llm_failed", extra={"alias": alias, "error": err})
        return LLMOutcome("", False, err)
