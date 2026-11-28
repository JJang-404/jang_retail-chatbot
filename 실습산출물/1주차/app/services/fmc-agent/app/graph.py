"""LangGraph 그래프 조립 (W1-P3-04 §1).

출처: 리테일 agent-orchestrator app/graph.py 복사 후 노드 교체(J-6).

START → router ─Command→ {diag_agent | nl2sql_agent | faq_agent | clarify}
워커 ─Command→ critic (nl2sql_agent 는 SQL 거절, faq_agent 는 근거 부족이면 responder 로 직행)
critic ─Command→ responder | (되돌림 ≤2회) 시나리오 워커
responder → END, clarify → END

공식 문서 확인(R-4) — 리테일 2026-11-14 확인, 같은 langgraph 1.2.22 를 쓰므로 그대로(설치본 import 로 재확인)
- `from langgraph.graph import StateGraph, START, END` · `add_messages` · 노드가 `Command[Literal[...]]` 를 반환해
  라우팅하고, 같은 노드에 `add_edge` 를 섞지 않는다 — https://docs.langchain.com/oss/python/langgraph/graph-api
- `from langgraph.types import Command` — https://reference.langchain.com/python/langgraph/types/Command
- `recursion_limit` 은 config 최상위 키, 초과 시 `GraphRecursionError`(langgraph.errors)
  — https://docs.langchain.com/oss/python/langgraph/graph-api
"""

from __future__ import annotations

import functools
import typing

from langgraph.graph import END, START, StateGraph

from app.agents.clarify import clarify
from app.agents.common import Deps
from app.agents.critic import critic
from app.agents.diag import diag_agent
from app.agents.faq import faq_agent
from app.agents.nl2sql.agent import nl2sql_agent
from app.agents.responder import responder
from app.agents.router import router
from app.state import GraphState

NODES = {
    "router": router,
    "diag_agent": diag_agent,
    "nl2sql_agent": nl2sql_agent,
    "faq_agent": faq_agent,
    "critic": critic,
    "responder": responder,
    "clarify": clarify,
}


def _bind(fn, deps: Deps):
    async def node(state: GraphState):
        return await fn(state, deps)

    functools.update_wrapper(node, fn)
    # 노드 모듈은 `from __future__ import annotations` 라 힌트가 문자열 → 원 모듈 기준으로 해석한 실제 타입을 넣는다
    hints = typing.get_type_hints(fn)
    node.__annotations__ = {"state": GraphState, "return": hints.get("return")}
    return node


def build_graph(deps: Deps):
    builder = StateGraph(GraphState)
    for name, fn in NODES.items():
        builder.add_node(name, _bind(fn, deps))
    builder.add_edge(START, "router")
    builder.add_edge("responder", END)
    builder.add_edge("clarify", END)
    return builder.compile()
