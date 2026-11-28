"""critic — 초안 검수와 되돌림 루프 (W1-P3-04 §4). 규칙(코드)만, LLM 없음.

출처: 리테일 agent-orchestrator app/agents/critic.py 의 루프 구조(MAX_LOOPS·attempts·되돌림 Command)를 복사하고
시나리오 규칙을 FMC 로 교체(J-6).

| 시나리오 | 규칙 |
|---|---|
| F1 check_f1 | (W1-P3-06-H) 진단 줄은 코드가 도구 필드로 만들어 먼저 보냈으므로 LLM 조치 줄만 본다 — 구간 ID ⊆ 도구 결과, '원인' 줄의 구간 = 도구 진단, 시각·숫자 ⊆ 도구 결과(반올림 허용), 마지막 수신 시각이 있는데 '기록 없음'류 금지, 원인 있는데 '모두 정상' 금지, 금지 표현·개조식·답 전체 350자·6줄 |
| F2 check_f2 | 실행한 SQL 이 답(먼저 보낸 줄 포함)에 그대로 있음, 설명 문장의 숫자 ⊆ 결과 행·질문·SQL 의 숫자, 금지 표현 |
| F3 check_f3 | 문장마다 [청크ID] 인용, 인용 ID ⊆ 검색 top-5, 답의 메시지 번호 ⊆ 인용 청크의 메시지 번호, 금지 표현 |

MAX_LOOPS = 2 — 위반이면 워커로 되돌리고 loop_count+1(FMC-F003-AC2). 2회 되돌린 뒤에도 남으면
F1: 코드 조치 줄(code_action)로 대신 — 진단 줄은 이미 나감(FMC-F003-AC2), F2·F3: 문제 가장 적은 초안 + needs_review('확인 필요').
F1 의 사실(시각·숫자·부정 표현)·문체 위반은 되돌리지 않고 즉시 코드 조치 줄로 대체한다(W1-P3-06-H — 첫 token 뒤 지연 최소화).
"""

from __future__ import annotations

import re
from typing import Literal

from langgraph.types import Command

from app.agents.common import Deps, last_user_text, node_start, trace_entry
from app.agents.diag import TIME, code_action, fmt_time
from app.agents.style import F1_MAX_CHARS, banned_phrases, non_bullet_lines
from app.agents.faq import CHUNK_REF, hit_message_ids, message_ids
from app.agents.nl2sql.agent import RESULT_HEADER, SQL_HEADER
from app.state import WORKER_OF

MAX_LOOPS = 2
# 한글은 \w 라 '\b' 를 쓰지 않고 ASCII 기준 앞뒤 확인('LINK-03은', '3건')
HOP_LIKE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,5}-\d{2}(?![0-9])")
NUMBER = re.compile(r"(?<![A-Za-z0-9_.])-?\d[\d,]*(?:\.\d+)?")
ID_LIKE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,6}-[A-Za-z0-9-]+|(?<![A-Za-z0-9])S\d+F\d+|\d{4}-\d{2}-\d{2}[T ]?[\d:.+Z]*")


def _hms(h: str, m: str, s: str | None) -> str:
    return f"{int(h):02d}:{m}:{s}" if s else f"{int(h):02d}:{m}"


# --------------------------------------------------------------------------- F1
# 시각이 있는데 '기록 없음'류로 쓴 경우(E2E F-4: "수신 시각은 정확히 기록되어 있지 않지만")
DENIAL = re.compile(r"기록(이|은|되어|돼)?\s*(있지\s*)?(없|않)|기록되지|확인(되지|할\s*수)\s*(않|없)|알\s*수\s*없|"
                    r"정보(가|는)?\s*없|미상|불명")
CONTRADICT_OK = re.compile(r"(모든|전\s*)\s*(구간|설비|경로)[^\n]{0,6}정상|이상\s*없")


def _walk(value, out: list) -> None:
    if isinstance(value, dict):
        for v in value.values():
            _walk(v, out)
    elif isinstance(value, list):
        for v in value:
            _walk(v, out)
    else:
        out.append(value)


def f1_allowed(facts: dict, question: str, tz: str) -> tuple[set[str], set[str], set[str]]:
    """도구 결과·코드 진단 줄·질문에서 나온 (구간 ID, 시각, 숫자) 허용 집합."""
    leaves: list = []
    for key in ("path", "alerts", "summary", "equipment", "value_alerts", "trend"):
        _walk(facts.get(key), leaves)
    code = facts.get("code") or ""
    ids = {str(v) for v in leaves if isinstance(v, str) and HOP_LIKE.fullmatch(v)} | set(HOP_LIKE.findall(code))
    times = {t for t in (fmt_time(v, tz) for v in leaves if isinstance(v, str) and len(v) >= 19 and v[4] == "-") if t}
    times |= {_hms(*m) for m in TIME.findall(code)}
    times |= {t[:5] for t in times}
    numbers = _allowed_numbers([v for v in leaves if isinstance(v, (int, float)) and not isinstance(v, bool)])
    numbers |= _allowed_numbers([TIME.sub(" ", ID_LIKE.sub(" ", code)), question])
    return ids, times, numbers


def nothing_wrong(facts: dict) -> bool:
    """도구 판정이 '이상 없음'인가 — 경로 정상(원인 없음)·값 이상 0건·문제 설비 0대."""
    mode, kf = facts.get("mode"), facts.get("key") or {}
    if mode == "path":
        return not kf.get("cause_hop") and kf.get("state") == "ok"
    if mode == "value":
        return not facts.get("value_alerts")
    if mode == "line":
        return not facts.get("problems")
    return False


def check_f1(state: dict, tz: str) -> list[str]:
    """조치 줄(LLM) 검수. 이슈 머리말 '구간' = 원인 구간 불일치(되돌림 대상, FMC-F003-AC2), 그 밖('사실'·'문체') = 즉시 코드 대체."""
    draft = state.get("draft", "")
    facts = state.get("facts") or {}
    streamed = state.get("streamed") or facts.get("code") or ""
    full = streamed + draft
    kf = facts.get("key") or {}
    issues: list[str] = []
    ids, times, numbers = f1_allowed(facts, last_user_text(state), tz)

    for hop in dict.fromkeys(HOP_LIKE.findall(draft)):
        if hop not in ids:
            issues.append(f"구간 {hop}: 도구 결과에 없는 구간")
    cause = kf.get("cause_hop")
    for line in draft.splitlines():
        if "원인" in line:
            named = set(HOP_LIKE.findall(line)) - {kf.get("equipment_id")}
            if cause and named and cause not in named:
                issues.append(f"구간 원인 구간을 {sorted(named)} 로 씀 — 도구 진단은 {cause}")
            elif not cause and kf and named:
                issues.append(f"구간 도구 진단은 원인 구간 없음인데 {sorted(named)} 를 원인으로 씀")
    if cause:
        for item, label in ((cause, "원인 구간"), (kf.get("last_seen"), "마지막 수신 시각"), (kf.get("owner"), "담당")):
            if item and item not in full:
                issues.append(f"구간 {label} {item} 이 답에 없음(FMC-F003-AC1)")
        if CONTRADICT_OK.search(draft):
            issues.append(f"사실 상태: 도구 진단은 {cause} {kf.get('state')} 인데 정상이라고 씀")

    for m in TIME.findall(draft):
        t = _hms(*m)
        if t not in times:
            issues.append(f"사실 시각 {t} 은 도구 결과에 없음")
    for tok in NUMBER.findall(TIME.sub(" ", ID_LIKE.sub(" ", draft))):
        n = tok.replace(",", "")
        if n not in numbers and n.lstrip("-") not in numbers:
            issues.append(f"사실 숫자 {tok} 은 도구 결과에 없음")
    if m := DENIAL.search(draft):  # 도구 결과는 코드 줄에 다 나갔다 — '기록 없음'류는 근거 없는 말
        has_seen = any(h.get("last_seen") for h in (facts.get("path") or {}).get("hops") or [])
        what = "마지막 수신 시각이 도구 결과에 있는데" if has_seen else "도구 결과에 없는 '없음' 판단"
        issues.append(f"사실 {what} '{m.group(0)}' 라고 씀")

    if nothing_wrong(facts) and not re.match(r"\s*-\s*조치\s*:\s*없음", draft):
        issues.append("사실 도구 판정은 이상 없음인데 조치를 만듦('- 조치: 없음' 으로 시작해야 함)")

    issues += [f"문체 {b}" for b in banned_phrases(draft)]
    bad = non_bullet_lines(draft)
    if bad:
        issues.append(f"문체 개조식 아님: '{bad[0][:30]}'")
    if sum(1 for ln in draft.splitlines() if ln.strip()) > 2:
        issues.append("문체 조치 줄 2개 초과")
    if facts.get("mode") == "path":
        if len(full) > F1_MAX_CHARS:
            issues.append(f"문체 길이 {len(full)}자 > {F1_MAX_CHARS}자")
        if sum(1 for ln in full.splitlines() if ln.strip()) > 6:
            issues.append("문체 줄 수 6개 초과")
    return issues


# --------------------------------------------------------------------------- F2
def _allowed_numbers(values) -> set[str]:
    out: set[str] = set()
    for v in values:
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)):
            out.add(str(int(v)) if float(v).is_integer() else repr(float(v)))
            if isinstance(v, float):
                for d in range(0, 5):
                    out.add(f"{v:.{d}f}")
                    out.add(f"{v:.{d}f}".rstrip("0").rstrip("."))
            continue
        for tok in NUMBER.findall(str(v)):
            out.add(tok.replace(",", ""))
    return out


def check_f2(state: dict) -> list[str]:
    draft = state.get("draft", "")
    facts = state.get("facts") or {}
    sql = facts.get("sql") or ""
    issues: list[str] = []
    if not sql or sql not in (state.get("streamed") or "") + draft:
        issues.append("실행한 SQL 이 답에 그대로 없음(FMC-F004-AC1)")
    explanation = draft.split(RESULT_HEADER)[0].split(SQL_HEADER)[0]
    rows = (facts.get("result") or {}).get("rows") or []
    allowed = _allowed_numbers([v for r in rows for v in r])
    allowed |= _allowed_numbers([last_user_text(state), sql, len(rows)])
    for tok in NUMBER.findall(ID_LIKE.sub(" ", explanation)):
        n = tok.replace(",", "")
        if n not in allowed and n.lstrip("-") not in allowed:
            issues.append(f"숫자 {tok} 이(가) 조회 결과에 없음")
    issues += [f"문체 {b}" for b in banned_phrases(explanation)]
    return issues


# --------------------------------------------------------------------------- F3
def check_f3(state: dict) -> list[str]:
    draft = state.get("draft", "")
    hits = state.get("retrieved") or []
    by_id = {h.get("chunk_id"): h for h in hits}
    issues: list[str] = []
    cited = CHUNK_REF.findall(draft)
    if not cited:
        issues.append("인용 [청크ID] 가 하나도 없음(FMC-F005-AC1)")
    for cid in dict.fromkeys(cited):
        if cid not in by_id:
            issues.append(f"[{cid}] 는 검색 top-5 에 없는 청크")
    body = CHUNK_REF.sub("", draft)
    sentences: list[str] = []
    # 개조식이면 줄이 단위(줄 끝 인용 1개로 그 줄 전체를 뒷받침), 아니면 문장 단위
    units = draft.splitlines() if not non_bullet_lines(draft) else re.split(r"(?<=[.!?。])\s+|\n+", draft)
    for s in units:
        s = s.strip()
        if s and not CHUNK_REF.sub("", s).strip(" .") and sentences:  # '…입니다. [ID]' — 인용만 있는 조각은 앞 문장에 붙인다
            sentences[-1] += " " + s
        elif s:
            sentences.append(s)
    for s in sentences:
        if len(CHUNK_REF.sub("", s).strip()) > 8 and not CHUNK_REF.search(s):
            issues.append(f"인용 없는 문장: '{s[:40]}'")
    supported = set().union(*(hit_message_ids(by_id[c]) for c in cited if c in by_id)) if cited else set()
    for mid in message_ids(body):
        if mid not in supported:
            issues.append(f"메시지 번호 {mid} 가 인용 청크에 없음")
    issues += [f"문체 {b}" for b in banned_phrases(body)]
    return issues


async def critic(state: dict, deps: Deps) -> Command[Literal["diag_agent", "nl2sql_agent", "faq_agent", "responder"]]:
    started = node_start("critic")
    scenario = state.get("scenario")
    loop = int(state.get("loop_count") or 0)
    if scenario == "F1":
        issues = check_f1(state, deps.settings.display_tz)
    elif scenario == "F2":
        issues = check_f2(state)
    elif scenario == "F3":
        issues = check_f3(state)
    else:
        issues = []
    attempt = [{"draft": state.get("draft", ""), "issues": issues}]

    if not issues:
        return Command(goto="responder", update={
            "critique": {"passed": True, "issues": []}, "needs_review": False, "attempts": attempt,
            "trace": trace_entry("critic", started, f"{scenario} 통과(되돌림 {loop}회)")})

    # F1: 사실·문체 위반은 되돌리지 않고 바로 코드 조치 줄로(진단 줄은 이미 도구 결과 그대로 나감).
    # 원인 구간 불일치('구간')만 FMC-F003-AC2 대로 최대 2회 되돌린다.
    f1_fallback = scenario == "F1" and (loop >= MAX_LOOPS or any(not i.startswith("구간") for i in issues))
    if scenario == "F1" and f1_fallback:
        facts = state.get("facts") or {}
        why = "상한 " + str(MAX_LOOPS) + "회" if loop >= MAX_LOOPS else "사실·문체 위반"
        return Command(goto="responder", update={
            "draft": code_action(facts), "critique": {"passed": False, "issues": issues}, "needs_review": False,
            "attempts": attempt,
            "trace": trace_entry("critic", started, f"F1 {why} → 코드 조치 줄로 대체: {'; '.join(issues)[:200]}")})

    if loop < MAX_LOOPS:
        return Command(goto=WORKER_OF[scenario], update={
            "critique": {"passed": False, "issues": issues}, "loop_count": loop + 1, "attempts": attempt,
            "trace": trace_entry("critic", started, f"{scenario} 위반 {len(issues)}건 → 되돌림 {loop + 1}/{MAX_LOOPS}: "
                                                    f"{'; '.join(issues)[:250]}")})

    # 상한 도달(F2·F3)
    history = (state.get("attempts") or []) + attempt
    best = min(history, key=lambda a: len(a["issues"]))
    return Command(goto="responder", update={
        "draft": best["draft"], "critique": {"passed": False, "issues": best["issues"]}, "needs_review": True,
        "attempts": attempt,
        "trace": trace_entry("critic", started, f"{scenario} 상한 {MAX_LOOPS}회 → 확인 필요: {'; '.join(best['issues'])[:200]}")})
