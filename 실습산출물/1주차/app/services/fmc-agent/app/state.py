"""그래프 상태 스키마와 리듀서 (W1-P3-04 §2).

출처: 리테일 agent-orchestrator app/state.py 복사 후 FMC로 교체(J-6).
설계 §2 대로 retrieved·facts·citations 는 덮어쓰기(워커가 되돌림 때 다시 채운다), messages·trace·attempts 만 누적.
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

Scenario = Literal["F1", "F2", "F3"]
SCENARIOS: tuple[str, ...] = ("F1", "F2", "F3")

# 시나리오 → 워커 노드(critic 되돌림 목적지)
WORKER_OF: dict[str, str] = {"F1": "diag_agent", "F2": "nl2sql_agent", "F3": "faq_agent"}


class GraphState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]  # 사용자 질문 + 최종 답변
    history: list[dict]  # 최근 대화(오래된 것부터)
    intent: str | None  # router 분류 결과(F1~F3 또는 unclear)
    scenario: str | None  # 확정 시나리오(critic 되돌림 목적지)
    scores: dict  # router 점수(clarify 선택지)
    slots: dict  # equipment_id, hop_id, message_ids, write_intent
    retrieved: list[dict]  # F3 근거 청크(top-5)
    facts: dict  # F1: diagnosis·hops·alerts / F2: sql·rows·columns
    draft: str  # 워커 초안 — 사람에게 직접 나가지 않는다(critic 통과 뒤 responder 가 보냄)
    streamed: str  # 워커가 critic 전에 이미 보낸 코드 문장(도구 결과 그대로, W1-P3-06-H 첫 token) — 최종 답 = streamed + draft
    cited_early: bool  # 워커가 citation 을 이미 보냈음 → responder 는 다시 보내지 않는다
    critique: dict | None  # {passed, issues[]}
    loop_count: int  # critic 되돌림 횟수(critic 만 증가)
    citations: list[dict]  # citation 이벤트 원본
    refusal: dict | None  # {kind: sql_rejected|no_evidence, reason}
    needs_review: bool  # 상한 도달 후에도 문제 남음 → '확인 필요'
    sql: str | None  # F2 에서 실제로 실행한 SQL 1개
    simulated: bool  # 가상 데이터 기반 응답(FMC-F007-AC3)
    clarify_options: list[str]  # 되묻기 선택지 2개
    attempts: Annotated[list[dict], operator.add]  # critic 이 본 초안 {draft, issues}
    trace: Annotated[list[dict], operator.add]  # 노드 실행 기록 {node, start_ms, end_ms, detail}
