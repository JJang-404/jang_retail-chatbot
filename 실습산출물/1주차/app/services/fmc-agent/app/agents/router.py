"""router (FC-04) — 의도 분류(F1 진단·F2 조회·F3 설명)와 슬롯 추출, `Command(goto=…)` 라우팅 (W1-P3-04 §3).

출처: 리테일 agent-orchestrator app/agents/router.py 복사 후 FMC로 교체(J-6). 점수 가드 방식은 리테일 그대로.

1. 쓰기 요청어(지워·삭제 …) → F2 고정(LLM 0회). nl2sql_agent 가 코드로 거절한다(설계 §3 '쓰기 요청').
2. chat-small 에 JSON 점수를 받는다(temperature 0). 파싱 실패 시 1회 재시도, 2회 실패면 단서어 점수만 쓴다.
3. 단서어 가드: 단서가 하나도 없으면 점수 0(→ 되묻기), LLM 1위에 단서가 없으면 ×0.5, 단서가 한 시나리오뿐이면 그쪽 ≥ 0.75.
4. 1위 < 0.6 또는 1·2위 차 < 0.15 → clarify(선택지 2개, FMC-F006-AC2).
5. 슬롯: equipment_id(EQP-03, '3번 설비'), hop_id(LINK-03·COL-01), message_ids(S6F11)는 규칙으로 뽑는다.
6. (W1-P3-06-H) 빠른 길: 단서어가 F1 하나뿐이고 설비 ID 가 있으면 LLM 없이 F1(점수 F1=1.0 — 임계 0.6·차 0.15 를 넘음).
   router LLM 1회(실측 1.7~4.5초)를 줄여 첫 token p95 3초(FMC-F003-AC3)를 지킨다. ROUTER_FAST_PATH=0 으로 끈다.
   값 이상 단서(diag.VALUE_CUE)가 있고 단서가 F1뿐이어도 빠른 길. F1 단서·분류 프롬프트에 값 이상·라인 현황 질문을 더했다
   — diag_agent 가 fmc-data 0.2.0 도구(/line/summary·/equipment·/alerts value·/trend)로 답한다.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Command

from app.agents.common import Deps, content_text, last_user_text, log, node_start, trace_entry
from app.agents.diag import VALUE_CUE
from app.agents.nl2sql.agent import WRITE_INTENT
from app.state import SCENARIOS, WORKER_OF

CONFIDENCE_MIN = 0.6  # FMC-F006-AC2
MARGIN_MIN = 0.15  # FMC-F006-AC2
CUE_ONLY_SCORE = 0.75
OFF_EVIDENCE_PENALTY = 0.5

SCENARIO_CUES = {
    "F1": re.compile(r"안\s*(와|옴|온다|들어)|들어오지|미수신|수신\s*(안|이\s*안|끊)|끊(겼|긴|김|어|어졌)|멈(췄|춤|춰)|"
                     r"안\s*보여|데이터가\s*없|연결\s*(이|안|끊)|통신\s*(이|장애|불량|끊)|진단|원인|왜\s*안|누락|지연|"
                     r"값\s*(이상|이탈|튀)|이상\s*(값|감지|알람|징후|있)|추세|트렌드|드리프트|이상치|현황|상태\s*(어때|알려|확인)"),
    "F2": re.compile(r"몇\s*(건|개|번|회|행|대)|건수|개수|횟수|평균|합계|총\s|최대|최소|최댓값|최솟값|추이|통계|목록|리스트|분포|"
                     r"조회|count|SQL|쿼리|행\s*수|마지막\s*(생존|수신)\s*(신호\s*)?시각|구간별|센서별|설비별"),
    "F3": re.compile(r"S\d+\s*F\d+|SECS|GEM(?![A-Za-z])|HSMS|SEMI|E5(?!\d)|E30(?!\d)|E37(?!\d)|메시지|프로토콜|규격|표준|뭐예요|뭔가요|무엇|의미|"
                     r"이란|란\s*\?|무슨\s*뜻|설명해|역할", re.IGNORECASE),
}
_EQP = re.compile(r"EQP\s*-?\s*(\d{1,2})", re.IGNORECASE)
_EQP_KO = re.compile(r"(\d{1,2})\s*번\s*(설비|장비|호기)")
_HOP = re.compile(r"(?<![A-Za-z0-9])(LINK|COL)\s*-?\s*(\d{1,2})(?![0-9])", re.IGNORECASE)
_MSG = re.compile(r"(?<![A-Za-z0-9])S\s*(\d{1,3})\s*F\s*(\d{1,3})(?![0-9])", re.IGNORECASE)  # 'S6F11이' 대응(한글은 \w)

ROUTER_PROMPT = """너는 반도체 설비 데이터 수집 모니터링(FMC) 챗봇의 의도 분류기다. 질문을 3개로 분류하고 JSON 한 개만 출력한다.
- F1 수집 진단·현황: 설비 데이터가 안 들어옴·끊김·지연의 원인 구간, 라인 현황, 값 이상(센서 값 이탈·추세) 여부를 묻는 질문 ("EQP-03 데이터가 안 들어와요", "3번 설비 왜 수신이 안 돼?", "지금 값 이상 있는 설비 있어요?")
- F2 데이터 조회: 건수·평균·최대·목록·추이처럼 DB 를 조회해야 답할 수 있는 수치 질문 ("어제 EQP-05 알람 몇 건?", "HTR_PV 평균")
- F3 프로토콜 설명: SECS/GEM·HSMS 메시지(S6F11 등)·표준 용어의 뜻을 묻는 질문 ("S6F11이 뭐예요?")
점수는 0~1 확신도. 질문이 짧거나 대상이 불분명하면(예: "이거 괜찮아?") 모든 점수를 0.5 미만으로 준다.
출력 형식(설명 금지): {"scores": {"F1": 0.0, "F2": 0.0, "F3": 0.0}}"""

_JSON_OBJ = re.compile(r"\{.*\}", re.DOTALL)


def rule_slots(question: str) -> dict:
    slots: dict = {}
    if m := _EQP.search(question or ""):
        slots["equipment_id"] = f"EQP-{int(m.group(1)):02d}"
    elif m := _EQP_KO.search(question or ""):
        slots["equipment_id"] = f"EQP-{int(m.group(1)):02d}"
    if m := _HOP.search(question or ""):
        slots["hop_id"] = f"{m.group(1).upper()}-{int(m.group(2)):02d}"
    msgs = [f"S{int(a)}F{int(b)}" for a, b in _MSG.findall(question or "")]
    if msgs:
        slots["message_ids"] = list(dict.fromkeys(msgs))
    if WRITE_INTENT.search(question or ""):
        slots["write_intent"] = True
    return slots


def cue_hits(question: str) -> set[str]:
    return {s for s, pat in SCENARIO_CUES.items() if pat.search(question or "")}


def guard_scores(scores: dict[str, float], question: str) -> tuple[dict[str, float], str]:
    cues = cue_hits(question)
    if not cues:
        return {s: 0.0 for s in scores}, "단서어 없음 → LLM 점수 무시"
    top = max(scores, key=scores.get)
    if top not in cues:
        adjusted = dict(scores)
        adjusted[top] = scores[top] * OFF_EVIDENCE_PENALTY
        if len(cues) == 1:
            (only,) = cues
            adjusted[only] = max(adjusted[only], CUE_ONLY_SCORE)
            return adjusted, f"LLM 1위 {top} 단서 없음 ×{OFF_EVIDENCE_PENALTY}, 단서 유일 {only} → {CUE_ONLY_SCORE}"
        return adjusted, f"LLM 1위 {top} 단서 없음 ×{OFF_EVIDENCE_PENALTY} (단서 {sorted(cues)})"
    return scores, f"단서 {sorted(cues)}"


def cue_only_scores(question: str) -> dict[str, float]:
    """LLM 이 2회 실패했을 때: 단서가 한 시나리오뿐이면 그쪽 0.75, 아니면 모두 0(→ 되묻기)."""
    cues = cue_hits(question)
    return {s: (CUE_ONLY_SCORE if len(cues) == 1 and s in cues else 0.0) for s in SCENARIOS}


def parse_router_json(text: str) -> dict[str, float] | None:
    m = _JSON_OBJ.search(text or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    raw = data.get("scores") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return None
    scores: dict[str, float] = {}
    for s in SCENARIOS:
        try:
            scores[s] = max(0.0, min(1.0, float(raw.get(s, 0) or 0)))
        except (TypeError, ValueError):
            scores[s] = 0.0
    return scores


def decide(scores: dict[str, float]) -> str:
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (top, top_s), (_, second_s) = ranked[0], ranked[1]
    if top_s < CONFIDENCE_MIN or (top_s - second_s) < MARGIN_MIN:
        return "unclear"
    return top


def _history_block(state: dict) -> str:
    turns = (state.get("history") or [])[-4:]
    if not turns:
        return ""
    lines = "\n".join(f"{t.get('role')}: {str(t.get('content'))[:200]}" for t in turns)
    return f"[이전 대화]\n{lines}\n\n"


async def router(state: dict, deps: Deps) -> Command[Literal["diag_agent", "nl2sql_agent", "faq_agent", "clarify"]]:
    started = node_start("router")
    question = last_user_text(state)
    slots = rule_slots(question)

    if slots.get("write_intent"):
        return Command(goto="nl2sql_agent", update={
            "intent": "F2", "scenario": "F2", "slots": slots, "scores": {"F2": 1.0},
            "trace": trace_entry("router", started, "intent=F2(쓰기 요청어 → 검사 경로, LLM 0회)")})

    cues = cue_hits(question)
    if deps.settings.router_fast_path and cues == {"F1"} and (slots.get("equipment_id") or VALUE_CUE.search(question)):
        why = f"설비 {slots['equipment_id']}" if slots.get("equipment_id") else "값 이상 단서"
        return Command(goto="diag_agent", update={
            "intent": "F1", "scenario": "F1", "slots": slots, "scores": {"F1": 1.0, "F2": 0.0, "F3": 0.0},
            "trace": trace_entry("router", started, f"intent=F1 빠른 길(단서 F1만 + {why}, LLM 0회) "
                                                    f"slots={json.dumps(slots, ensure_ascii=False)}")})

    llm = deps.llms.get(deps.settings.model_router, 0.0, deps.settings.router_timeout_s)
    messages = [SystemMessage(content=ROUTER_PROMPT), HumanMessage(content=_history_block(state) + f"[질문]\n{question}")]
    parsed, failures = None, 0
    for _ in range(2):
        deps.stats["llm_calls"] += 1
        try:
            resp = await asyncio.wait_for(llm.ainvoke(messages), timeout=deps.settings.router_timeout_s)
            parsed = parse_router_json(content_text(resp))
        except Exception as exc:
            log.warning("router_llm_failed", extra={"error": f"{type(exc).__name__}: {str(exc)[:120]}"})
            parsed = None
        if parsed:
            deps.stats["llm_ok"] += 1
            break
        failures += 1

    if parsed:
        scores, guard_txt = guard_scores(parsed, question)
        llm_txt = ",".join(f"{k}={v:.2f}" for k, v in parsed.items())
    else:
        scores, guard_txt, llm_txt = cue_only_scores(question), f"LLM 실패 {failures}회 → 단서어 점수만", "-"
    intent = decide(scores)
    detail = f"intent={intent} llm[{llm_txt}] 가드: {guard_txt} slots={json.dumps(slots, ensure_ascii=False)}"
    update = {"intent": intent, "scenario": None if intent == "unclear" else intent, "slots": slots,
              "scores": scores, "trace": trace_entry("router", started, detail)}
    return Command(goto="clarify" if intent == "unclear" else WORKER_OF[intent], update=update)
