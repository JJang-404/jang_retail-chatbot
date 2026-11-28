"""clarify (FC-04) — 의도가 애매할 때 선택지 2개로 되묻기(FMC-F006-AC2). LLM 없음(템플릿).

출처: 리테일 agent-orchestrator app/agents/clarify.py 복사 후 수정(J-6). FMC 계약은 AgentEvent.node 에 clarify 가 있어
agent 이벤트를 보내고, 선택지는 done.clarify.options 로도 내보낸다. 검증할 사실이 없는 고정 문구라 responder 를 거치지 않는다.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage

from app.agents.common import Deps, emit_tokens, node_start, trace_entry

LABELS = {"F1": "수집 끊김 진단(예: EQP-03 데이터가 안 들어와요)",
          "F2": "데이터 조회(예: EQP-03 알람 몇 건?)",
          "F3": "프로토콜 설명(예: S6F11이 뭐예요?)"}
DEFAULT_ORDER = ["F1", "F2", "F3"]


def clarify_options(scores: dict) -> list[str]:
    ranked = sorted(DEFAULT_ORDER, key=lambda s: -float((scores or {}).get(s, 0)))
    return [LABELS[s] for s in ranked[:2]]


async def clarify(state: dict, deps: Deps) -> dict:
    started = node_start("clarify")
    options = clarify_options(state.get("scores") or {})
    text = f"- 질문 범위 불명확 — 하나 선택\n- 1) {options[0]}\n- 2) {options[1]}"
    emit_tokens(text)
    return {"messages": [AIMessage(content=text)], "clarify_options": options, "simulated": deps.settings.simulated_data,
            "trace": trace_entry("clarify", started, "선택지 2개 되묻기")}
