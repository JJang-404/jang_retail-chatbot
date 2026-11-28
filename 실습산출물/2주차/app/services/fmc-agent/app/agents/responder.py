"""responder — 사람에게 나가는 토큰을 만드는 유일한 노드(W1-P3-04 §1). LLM 없음.

출처: 리테일 agent-orchestrator app/agents/responder.py 복사 후 수정(J-6).
순서: citation 이벤트(전부) → token 이벤트(초안을 어절 단위로) → (그래프 종료 후 API 가 done)
- F1: 구간 상태표(path_status)·알람 인용, F2: 쿼리 결과(query#1), F3: 답에 [청크ID] 로 인용된 청크(없으면 상위 1개)
- 거절(refusal)이면 근거가 없으므로 citation 을 보내지 않는다.
- needs_review 면 끝에 '확인 필요: <남은 문제>'를 붙인다.
- W1-P3-06-H: 워커가 critic 전에 코드 줄(state.streamed, 도구 결과 그대로)과 citation 을 먼저 보냈으면
  responder 는 나머지(검수 통과한 draft)만 보낸다. 최종 메시지 = streamed + draft.
"""

from __future__ import annotations

from langchain_core.messages import AIMessage

from app.agents.common import Deps, emit, emit_tokens, node_start, trace_entry
from app.agents.faq import CHUNK_REF, chunk_citation

MAX_CITATIONS = 5


def select_citations(state: dict) -> list[dict]:
    if state.get("refusal"):
        return []
    if state.get("scenario") == "F3":
        hits = {h.get("chunk_id"): h for h in state.get("retrieved") or []}
        cited = [c for c in dict.fromkeys(CHUNK_REF.findall(state.get("draft", ""))) if c in hits]
        return [chunk_citation(hits[c]) for c in cited][:MAX_CITATIONS] or [chunk_citation(h) for h in
                                                                         list(hits.values())[:1]]
    return (state.get("citations") or [])[:MAX_CITATIONS]


def remaining_text(state: dict) -> str:
    """아직 보내지 않은 부분 — 검수 통과한 draft(+ 확인 필요)."""
    text = (state.get("draft") or "").strip()
    if state.get("needs_review"):
        issues = (state.get("critique") or {}).get("issues") or []
        reason = "; ".join(issues[:3]) if issues else "검수 상한 도달 — 사람 확인 필요"
        text += "\n\n확인 필요: " + reason
    return text


def final_text(state: dict) -> str:
    return (state.get("streamed") or "") + remaining_text(state)


async def responder(state: dict, deps: Deps) -> dict:
    started = node_start("responder")
    citations = select_citations(state)
    if not state.get("cited_early"):
        for c in citations:  # 1) citation 먼저
            emit({"type": "citation", **c})
    emit_tokens(remaining_text(state))  # 2) 어절 단위 token(먼저 보낸 코드 줄 뒤에 이어 붙음)
    text = final_text(state)
    detail = (f"citation {len(citations)}건, 글자 {len(text)}, needs_review={bool(state.get('needs_review'))}, "
              f"refusal={(state.get('refusal') or {}).get('kind')}")
    return {"messages": [AIMessage(content=text)], "citations": citations,
            "trace": trace_entry("responder", started, detail)}
