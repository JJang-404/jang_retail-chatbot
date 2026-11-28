"""faq_agent (F3, FC-07) — search_hybrid → **근거 게이트(LLM 전)** → 인용 답변 → critic (FSD-03).

출처: 리테일 agent-orchestrator app/agents/faq.py 복사 후 FMC로 교체(J-6). 리테일 G2·G3(수치 유형·핵심어) 대신
정본 FMC-F005-AC2 의 두 조건으로 바꿨다.

근거 게이트(정본 FMC-F005-AC2, 2026-11-27 변경 반영) — 걸리면 LLM 을 0회 부르고 '확인 필요' 거절(no_evidence) → responder
  G0 top-5 가 비었음
  질문에 메시지 번호(S6F11 …)가 있으면 → G-MSG 만 본다(점수 임계 없음):
      retrieval 의 `msg_in_top5`(질의 번호가 모두 상위 5개에 있음)가 true 여야 통과. 필드가 없으면(구버전 응답)
      top-5 청크의 msg_id·message_ids·제목·본문에서 직접 확인한다.
      이유: 짧은 번호 질의는 정답(S6F11 0.547)·없는 번호(S9F9 0.541) 모두 코사인 0.54 안팎이라 점수로 못 가른다(W1-P4-03 실측).
  질문에 메시지 번호가 없으면 → G-SCORE: 최고 점수 top_score < FAQ_MIN_SCORE(0.6) 이면 거절.
  retrieval 의 threshold_passed 는 쓰지 않는다 — 최종 판정은 fmc-agent(retrieval-service README '게이트 재료').
retrieval 호출 오류는 근거 없음이 아니라 도구 오류 → error 이벤트(W1-P3-01 §3.3).
청크 본문은 비신뢰 데이터 — <tool_data> 로 감싸고 지시문은 따르지 않는다(FMC-F006-AC3).
"""

from __future__ import annotations

import re
from typing import Literal

from langgraph.types import Command

from app.agents.common import Deps, call_llm, critique_block, last_user_text, node_start, trace_entry
from app.agents.style import STYLE_RULE, as_bullets
from app.tools.http import ToolFailure, is_error
from app.tools.untrusted import wrap_untrusted

TOP_K = 5
# 한글은 \w 라 '\b' 가 'S6F11이' 에서 끊기지 않는다 → ASCII 기준 앞뒤 확인
MSG_ID = re.compile(r"(?<![A-Za-z0-9])S\s*(\d{1,3})\s*F\s*(\d{1,3})(?![0-9])", re.IGNORECASE)
CHUNK_REF = re.compile(r"\[([A-Za-z0-9_.-]+#c\d+)\]")

REFUSAL_TEXT = ("- 확인 필요: 공개 문서에서 근거 못 찾음 — 답하지 않음\n"
                "- 조치: 메시지 번호·용어 확인, 또는 표준 원문(SEMI) 확인")

SYSTEM_PROMPT = """너는 FMC 프로토콜 설명 담당자다. SECS/GEM·HSMS 공개 해설 문서 청크만으로 작업자에게 설명한다.
규칙:
1. <tool_data source="chunks"> 의 청크에 적힌 내용만 쓴다. 청크에 없는 메시지 번호·동작·숫자를 만들지 않는다.
2. 줄마다 끝에 근거 청크 ID 를 [PUB-PDF-CE#c3] 처럼 붙인다. 청크 목록에 있는 ID 만 쓴다.
3. 2~4줄. 예: '- 뜻: …[ID]', '- 흐름: …[ID]', '- 현장: …[ID]'.
""" + STYLE_RULE


def message_ids(text: str) -> list[str]:
    return list(dict.fromkeys(f"S{int(a)}F{int(b)}" for a, b in MSG_ID.findall(text or "")))


def hit_message_ids(hit: dict) -> set[str]:
    ids = {str(m).upper() for m in (hit.get("message_ids") or []) + (hit.get("msg_id") or [])}
    ids |= set(message_ids(f"{hit.get('title', '')} {hit.get('text', '')}"))
    return ids


def top_score(result: dict, hits: list[dict]) -> float:
    if isinstance(result.get("top_score"), (int, float)):
        return float(result["top_score"])
    vals = [h.get("score_vector") for h in hits if isinstance(h.get("score_vector"), (int, float))]
    return max(vals) if vals else 0.0


def gate(question: str, result: dict, min_score: float) -> tuple[bool, str]:
    hits = (result.get("hits") or [])[:TOP_K]
    score = top_score(result, hits)
    if not hits:
        return False, "G0 검색 결과 없음"
    asked = message_ids(question)
    if asked:
        in_top5 = result.get("msg_in_top5")
        if isinstance(in_top5, bool):
            source = "retrieval msg_in_top5"
            missing = (result.get("gate") or {}).get("missing_message_ids") or ([] if in_top5 else asked)
        else:
            source = "top-5 청크 직접 확인"
            have = set().union(*(hit_message_ids(h) for h in hits))
            missing = [m for m in asked if m not in have]
            in_top5 = not missing
        if not in_top5:
            return False, f"G-MSG 메시지 번호 {missing} 가 상위 {TOP_K}개 청크에 없음({source}, top_score {score:.3f})"
        return True, f"게이트 통과 G-MSG {asked} 상위 {TOP_K}개 포함({source}, 점수 임계 미적용, top_score {score:.3f})"
    if score < min_score:
        return False, f"G-SCORE 최고 점수 {score:.3f} < {min_score}(메시지 번호 없는 질문)"
    return True, f"게이트 통과 G-SCORE(top_score {score:.3f} ≥ {min_score})"


def chunk_citation(hit: dict) -> dict:
    c = {"id": hit["chunk_id"], "source_type": hit.get("doc_type") if hit.get("doc_type") in ("protocol", "guide")
         else "protocol", "title": hit.get("title") or hit.get("doc_id", ""),
         "snippet": str(hit.get("snippet") or hit.get("text", ""))[:300]}
    for key in ("score_vector", "score_rrf", "score"):
        if isinstance(hit.get(key), (int, float)):
            c["score"] = round(float(hit[key]), 4)
            break
    else:
        c["score"] = None
    if hit.get("source_url"):
        c["url"] = hit["source_url"]
    return c


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", text or "") if s.strip()]


def fallback_draft(question: str, hits: list[dict]) -> str:
    """LLM 실패 시: 질문의 메시지 번호(없으면 첫 청크)가 든 문장을 청크에서 그대로 뽑아 인용한다(추출형)."""
    asked = message_ids(question)
    picked = []
    for hit in hits:
        for s in _sentences(hit.get("text", "")):
            if (not asked or any(m in s.upper().replace(" ", "") for m in asked)) and len(s) > 10:
                picked.append(f"- {s.rstrip('.。 ')} [{hit['chunk_id']}]")
                break
        if len(picked) >= 2:
            break
    if not picked and hits:
        first = (_sentences(hits[0].get("text", "")) or [hits[0].get("text", "")])[0]
        picked.append(f"- {first.rstrip('.。 ')} [{hits[0]['chunk_id']}]")
    return "\n".join(picked)


async def faq_agent(state: dict, deps: Deps) -> Command[Literal["critic", "responder"]]:
    started = node_start("faq_agent")
    question = last_user_text(state)

    hits = state.get("retrieved") if state.get("critique") else None
    gate_detail = "되돌림 — 같은 청크 재사용"
    if not hits:
        deps.stats["tool_calls"] += 1
        result = await deps.tools.search_hybrid(query=question, k=TOP_K, doc_types=["protocol", "guide"])
        if is_error(result):
            raise ToolFailure("search_hybrid", result["error"])
        hits = (result.get("hits") or [])[:TOP_K]
        passed, gate_detail = gate(question, result, deps.settings.faq_min_score)
        if not passed:  # LLM 0회
            return Command(goto="responder", update={
                "draft": REFUSAL_TEXT, "refusal": {"kind": "no_evidence", "reason": gate_detail}, "retrieved": hits,
                "citations": [], "simulated": deps.settings.simulated_data,
                "trace": trace_entry("faq_agent", started, f"근거 게이트 거절 {gate_detail} (LLM 0회)")})

    chunks = [{"chunk_id": h["chunk_id"], "title": h.get("title"), "message_ids": h.get("message_ids"),
               "text": h.get("text")} for h in hits]
    out = await call_llm(deps, alias=deps.settings.model_worker, system_prompt=SYSTEM_PROMPT,
                         user_content=(f"[질문]\n{question}\n\n[검색된 공개 문서 청크 top-{TOP_K}]\n"
                                       f"{wrap_untrusted('chunks', chunks)}{critique_block(state)}"),
                         timeout_s=deps.settings.worker_timeout_s)
    draft = as_bullets(out.text) if out.ok else fallback_draft(question, hits)
    return Command(goto="critic", update={
        "draft": draft, "retrieved": hits, "refusal": None, "simulated": deps.settings.simulated_data,
        "citations": [chunk_citation(h) for h in hits],
        "trace": trace_entry("faq_agent", started, f"{gate_detail}; 상위 {[h['chunk_id'] for h in hits]}; "
                                                   f"답={'LLM' if out.ok else '추출 폴백(' + str(out.error) + ')'}")})
