"""F2 답할 수 있는 질문인가 — SQL 생성(LLM) 전에 코드로 거른다 (W1-P3-06-H, E2E F-1).

1. 개념 검사: 카탈로그 `not_answerable_yet`(정본 사본, 고치지 않음)의 질문 유형에 걸리면 SQL 을 만들지 않는다.
   카탈로그 문장은 자연어라 유형마다 감지 정규식을 여기 둔다(question_pattern 앞부분으로 카탈로그 항목과 연결).
2. 기간 검사: 질문의 날짜 말(어제·그제·오늘·N일 전·지난주·YYYY-MM-DD·M월 D일)을 Asia/Seoul 날짜로 바꾸고,
   데이터가 있는 날짜(고정 SQL 1개, fmc_ro·검사기 통과)와 겹치지 않으면 SQL 을 만들지 않는다.
결과
- 개념 불가 + 카탈로그 fallback 있음 → 되묻기(선택지 2개, done.clarify)
- 개념 불가(fallback 없음) 또는 기간 밖 → 거절 refusal.kind=no_evidence(근거 데이터 없음) + 사유
LLM 0회. DB 는 기간 검사 1회(날짜 말이 있을 때만).
"""

from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

# (카탈로그 question_pattern 앞부분, 감지 정규식)
CONCEPT_RULES: list[tuple[str, re.Pattern]] = [
    ("Step·센서별 '알람'", re.compile(r"(step|스텝|단계)\s*\d*[^\n]{0,12}알람|알람[^\n]{0,12}(step|스텝|단계)", re.IGNORECASE)),
    ("Lot·Wafer 시작·끝", re.compile(r"(lot|로트|랏|wafer|웨이퍼)[^\n]{0,10}(시작|끝|종료|투입|완료)\s*(시각|시간)?|세정\s*(이벤트|시각|몇|횟수)",
                                     re.IGNORECASE)),
    ("silver·gold", re.compile(r"(?<![A-Za-z])(silver|gold)(?![A-Za-z])|실버|골드", re.IGNORECASE)),
]
_STEP_NO = re.compile(r"(?:step|스텝|단계)\s*(\d+)", re.IGNORECASE)
_GAP = re.compile(r"\s*\(G-\d+\)")

COVERAGE_SQL = {
    "ops.alert": "SELECT (at_ts AT TIME ZONE 'Asia/Seoul')::date AS d, min(at_ts) AS first_ts, max(at_ts) AS last_ts "
                 "FROM ops.alert GROUP BY 1 ORDER BY 1 LIMIT 1000",
    "bronze.heartbeat": "SELECT (received_ts AT TIME ZONE 'Asia/Seoul')::date AS d, min(received_ts) AS first_ts, "
                        "max(received_ts) AS last_ts FROM bronze.heartbeat GROUP BY 1 ORDER BY 1 LIMIT 1000",
}
_ALARM = re.compile(r"알람|alert|경보", re.IGNORECASE)


def concept_block(question: str, catalog: dict) -> dict | None:
    """카탈로그 not_answerable_yet 항목(dict) 또는 None."""
    entries = catalog.get("not_answerable_yet") or []
    for prefix, pat in CONCEPT_RULES:
        if pat.search(question or ""):
            for e in entries:
                if str(e.get("question_pattern", "")).startswith(prefix):
                    return e
            return {"question_pattern": prefix, "reason": "카탈로그에 이 조회 대상 칼럼·테이블 없음"}
    return None


def requested_dates(question: str, today: dt.date) -> tuple[str, list[dt.date]] | None:
    """(질문 속 날짜 말, 날짜 목록) 또는 None(날짜 말 없음)."""
    q = question or ""
    if m := re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", q):
        d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return m.group(0), [d]
    if m := re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", q):
        d = dt.date(today.year, int(m.group(1)), int(m.group(2)))
        return m.group(0), [d]
    if m := re.search(r"(\d{1,2})\s*일\s*전", q):
        return m.group(0), [today - dt.timedelta(days=int(m.group(1)))]
    for word, delta in (("그저께", 2), ("그제", 2), ("어제", 1), ("전날", 1), ("오늘", 0), ("금일", 0)):
        if word in q:
            return word, [today - dt.timedelta(days=delta)]
    if "지난주" in q or "지난 주" in q:
        monday = today - dt.timedelta(days=today.weekday() + 7)
        return "지난주", [monday + dt.timedelta(days=i) for i in range(7)]
    if "이번주" in q or "이번 주" in q:
        monday = today - dt.timedelta(days=today.weekday())
        return "이번 주", [monday + dt.timedelta(days=i) for i in range((today - monday).days + 1)]
    return None


def coverage_table(question: str) -> str:
    return "ops.alert" if _ALARM.search(question or "") else "bronze.heartbeat"


def parse_coverage(result: dict) -> list[tuple[dt.date, str, str]] | None:
    """고정 SQL 결과 → [(날짜, 첫 시각, 끝 시각)]. 모양이 다르면 None(기간 검사 생략)."""
    try:
        cols = [c.lower() for c in result.get("columns") or []]
        if cols[:3] != ["d", "first_ts", "last_ts"]:
            return None
        out = []
        for d, first, last in (r[:3] for r in result.get("rows") or []):
            day = d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)[:10])
            out.append((day, str(first), str(last)))
        return out
    except (TypeError, ValueError, IndexError):
        return None


def _hm(ts: str, tz: str) -> str:
    try:
        v = dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if v.tzinfo is None:
            v = v.replace(tzinfo=dt.timezone.utc)
        return v.astimezone(ZoneInfo(tz)).strftime("%H:%M")
    except ValueError:
        return "-"


def coverage_text(cov: list[tuple[dt.date, str, str]], tz: str, limit: int = 3) -> str:
    recent = cov[-limit:]
    return ", ".join(f"{d.isoformat()} {_hm(a, tz)}~{_hm(b, tz)}" for d, a, b in recent) or "없음"


def today_in(tz: str) -> dt.date:
    return dt.datetime.now(ZoneInfo(tz)).date()


def clean_reason(text: str) -> str:
    return _GAP.sub("", text or "").strip()


def plan(question: str, catalog: dict, coverage: list[tuple[dt.date, str, str]] | None, tz: str,
         today: dt.date | None = None) -> dict | None:
    """답할 수 없으면 {kind: clarify|refuse, lines[], reason, options?} — 아니면 None."""
    today = today or today_in(tz)
    concept = concept_block(question, catalog)
    req = requested_dates(question, today)
    lines: list[str] = []
    reasons: list[str] = []
    out_of_range = False
    if concept:
        why = clean_reason(concept.get("reason", ""))
        lines.append(f"- 답 못 함: {why}")
        reasons.append(f"카탈로그 not_answerable_yet '{concept.get('question_pattern')}': {why}")
    if req and coverage is not None:
        word, days = req
        have = {d for d, _, _ in coverage}
        if not have & set(days):
            out_of_range = True
            span = days[0].isoformat() if len(days) == 1 else f"{days[0].isoformat()}~{days[-1].isoformat()}"
            lines.append(f"- 기간: {word}({span}) 데이터 없음 — 데이터 있는 날 {coverage_text(coverage, tz)}")
            reasons.append(f"요청 기간 {word}({span}) 데이터 없음")
    if not concept and not out_of_range:
        return None

    latest = coverage[-1][0] if coverage else None
    when = req[0] if req and not out_of_range else ("오늘" if latest == today else (latest.isoformat() if latest else ""))
    when = f"{when} " if when else ""
    if concept and concept.get("fallback"):
        step = _STEP_NO.search(question or "")
        step_txt = f"Step{step.group(1)}" if step else "Step"
        options = [f"{when}경로 알람 건수(설비·구간별)", f"{when}{step_txt} trace 행 수(bronze.trace step_no)"]
        lines.append(f"- 대신 조회 가능: 1) {options[0]} 2) {options[1]}")
        return {"kind": "clarify", "lines": lines, "reason": "; ".join(reasons), "options": options}
    if out_of_range and not concept:
        lines.append(f"- 조치: {('오늘' if latest == today else '데이터 있는 날')} 기준으로 다시 질문")
    return {"kind": "refuse", "lines": lines, "reason": "; ".join(reasons)}
