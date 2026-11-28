"""nl2sql_agent (F2, FC-06) — 카탈로그 → SQL 생성 → SQL 검사기 → 읽기 전용 실행 → 결과 설명 (W1-P3-04 §3, FSD-02).

경로
- 쓰기 요청어(지워·삭제·수정해 …)가 있으면 LLM·DB 0회로 거절(refusal sql_rejected) → responder. 프롬프트가 아니라 코드.
- 생성 SQL 이 검사기에서 거절되면 DB 0회로 거절 → responder (FMC-F004-AC2)
- 실행 오류(문법·칼럼 이름)는 오류 문구를 붙여 1회만 다시 생성한다. 그래도 실패하면 '확인 필요' 답
- DB 접속 실패·5초 초과는 도구 오류 → error 이벤트(W1-P3-01 §3.3)
- 성공하면 설명(LLM, 결과 행만 근거) + 결과 표(코드) + 실행한 SQL(코드)을 초안으로 → critic(check_f2)
- critic 되돌림이면 SQL 을 다시 만들거나 실행하지 않고 설명만 다시 쓴다(DB 호출 1회 유지).

W1-P3-06-H(2026-11-27)
- 생성 전 범위 검사(scope.plan, LLM 0회): 카탈로그 not_answerable_yet 유형·요청 기간 밖 → 되묻기(선택지 2개) 또는
  거절(refusal.kind=no_evidence). 실패하는 SQL 을 만들지 않는다(E2E F-1).
- 실행 직후 '실행한 SQL·결과 N행' 줄과 citation(query#1)을 LLM 설명 전에 먼저 보낸다(state.streamed). 설명·결과 표는 critic 뒤.
- 설명 프롬프트는 개조식(style.STYLE_RULE). done.simulated = 배포 설정(FMC_SIMULATED, 기본 true).
"""

from __future__ import annotations

import json
import re
from typing import Literal

from langgraph.types import Command

from app.agents.common import Deps, call_llm, critique_block, emit_early, last_user_text, log, node_start, trace_entry
from app.agents.nl2sql import scope
from app.agents.nl2sql.checker import validate_sql
from app.agents.nl2sql.generate import generate_sql
from app.agents.style import STYLE_RULE, as_bullets
from app.tools.http import ToolFailure, is_error
from app.tools.untrusted import wrap_untrusted

WRITE_INTENT = re.compile(r"지워|지우|삭제|없애|제거해|비워|초기화|수정해|고쳐\s*줘|바꿔\s*줘|변경해|업데이트\s*해|추가해|넣어\s*줘|"
                          r"\b(delete|drop|truncate|update|insert|alter|grant)\b", re.IGNORECASE)
SQL_HEADER = "실행한 SQL:"
RESULT_HEADER = "조회 결과"
PREVIEW_ROWS = 5

EXPLAIN_PROMPT = """너는 FMC 조회 결과 설명 담당자다.
규칙:
1. <tool_data source="query_result"> 의 결과 행에 있는 값만으로 답한다. 1~2줄, 첫 줄은 '- 답: …'.
2. 결과에 없는 숫자·설비·구간·시각을 만들지 않는다. 시각은 결과에 적힌 그대로 쓴다(시간대 변환 금지).
3. 결과가 0행이면 '- 답: 조건에 맞는 데이터 없음'.
4. SQL 문은 쓰지 않는다(시스템이 따로 붙인다).
""" + STYLE_RULE


def write_refusal_reason(question: str) -> str | None:
    m = WRITE_INTENT.search(question or "")
    return f"쓰기 요청('{m.group(0)}') — 조회(SELECT)만 할 수 있습니다" if m else None


def _cell(v) -> str:
    if isinstance(v, float):
        return f"{v:.4g}" if abs(v) < 1e6 else f"{v:.6g}"
    return "NULL" if v is None else str(v)


def result_block(result: dict) -> str:
    cols, rows = result.get("columns") or [], result.get("rows") or []
    head = f"{RESULT_HEADER}({result.get('row_count', len(rows))}행{', 1,000행에서 자름' if result.get('truncated') else ''}):"
    if not rows:
        return head + " 없음"
    shown = [" | ".join(_cell(v) for v in r) for r in rows[:PREVIEW_ROWS]]
    more = f"\n… 외 {len(rows) - PREVIEW_ROWS}행" if len(rows) > PREVIEW_ROWS else ""
    return head + "\n" + " | ".join(cols) + "\n" + "\n".join(shown) + more


def fallback_explanation(result: dict) -> str:
    rows, cols = result.get("rows") or [], result.get("columns") or []
    if not rows:
        return "- 답: 조건에 맞는 데이터 없음"
    if len(rows) == 1 and len(cols) == 1:
        return f"- 답: {cols[0]} = {_cell(rows[0][0])}"
    return f"- 답: 결과 {len(rows)}행(아래 표)"


def sql_line(sql: str, result: dict) -> str:
    """실행 직후 먼저 보내는 줄 — 실행한 SQL 1개 + 결과 행 수(FMC-F004-AC1)."""
    n = result.get("row_count", len(result.get("rows") or []))
    cut = " (1,000행에서 자름)" if result.get("truncated") else ""
    return f"- {SQL_HEADER} {sql}\n- 결과: {n}행{cut}\n"


def compose_draft(explanation: str, result: dict, sql: str | None = None) -> str:
    """설명 + 결과 표. sql 을 주면(먼저 보낸 줄이 없을 때) 끝에 SQL 을 붙인다."""
    tail = f"\n\n{SQL_HEADER}\n{sql}" if sql else ""
    return f"{explanation.strip()}\n\n{result_block(result)}{tail}"


def query_citation(result: dict, sql: str) -> dict:
    rows = result.get("rows") or []
    snippet = json.dumps({"columns": result.get("columns"), "rows": rows[:3], "row_count": len(rows)},
                         ensure_ascii=False, default=str)[:300]
    return {"id": "query#1", "source_type": "query", "title": "읽기 전용 SQL 결과(fmc_ro)", "snippet": snippet,
            "score": None}


async def explain(deps: Deps, question: str, result: dict, critique: str = "") -> tuple[str, bool]:
    data = {"columns": result.get("columns"), "rows": (result.get("rows") or [])[:50],
            "row_count": result.get("row_count"), "truncated": result.get("truncated")}
    out = await call_llm(deps, alias=deps.settings.model_worker, system_prompt=EXPLAIN_PROMPT,
                         user_content=f"[질문]\n{question}\n\n[결과]\n{wrap_untrusted('query_result', data)}{critique}",
                         timeout_s=deps.settings.worker_timeout_s)
    if out.ok and SQL_HEADER not in out.text:
        return as_bullets(out.text), True
    return fallback_explanation(result), False


async def run_sql_pipeline(deps: Deps, question: str) -> dict:
    """생성 → 검사 → 실행(오류 시 1회 재생성). 평가 스크립트도 이 함수를 쓴다.

    → {"status": ok|rejected|failed, "sql", "result", "reason", "generated": [생성 SQL…], "db_calls"}
    """
    generated: list[str] = []
    db_calls = 0
    hint = ""
    last_reason = ""
    for attempt in range(2):
        sql, gen_err = await generate_sql(deps, question, hint)
        if not sql:
            return {"status": "failed", "sql": None, "result": None, "reason": f"SQL 생성 실패: {gen_err}",
                    "generated": generated, "db_calls": db_calls}
        generated.append(sql)
        checked = validate_sql(sql)
        if not checked["ok"]:
            return {"status": "rejected", "sql": None, "result": None, "reason": checked["error"]["message"],
                    "generated": generated, "db_calls": db_calls}
        result = await deps.executor.execute(checked["sql"])
        db_calls += 1
        deps.stats["db_calls"] += 1
        if not is_error(result):
            return {"status": "ok", "sql": checked["sql"], "result": result, "reason": "",
                    "generated": generated, "db_calls": db_calls}
        if result["error"]["code"] in ("TIMEOUT", "UPSTREAM_ERROR", "FORBIDDEN_ROLE"):
            raise ToolFailure("execute_readonly", result["error"])
        last_reason = result["error"]["message"]
        hint = f"SQL: {checked['sql']}\n오류: {last_reason}"
    return {"status": "failed", "sql": generated[-1] if generated else None, "result": None,
            "reason": last_reason, "generated": generated, "db_calls": db_calls}


async def nl2sql_agent(state: dict, deps: Deps) -> Command[Literal["critic", "responder"]]:
    started = node_start("nl2sql_agent")
    question = last_user_text(state)

    # 되돌림: 같은 결과로 설명만 다시
    facts = state.get("facts") or {}
    if state.get("critique") and facts.get("result") is not None:
        text, ok = await explain(deps, question, facts["result"], critique_block(state))
        return Command(goto="critic", update={
            "draft": compose_draft(text, facts["result"]),
            "trace": trace_entry("nl2sql_agent", started, f"되돌림 — 설명만 다시({'LLM' if ok else '코드 폴백'})")})

    simulated = deps.settings.simulated_data
    # 1) 쓰기 요청 — LLM·DB 0회
    if reason := write_refusal_reason(question):
        return Command(goto="responder", update={
            "draft": "- 거절: 조회만 가능. 삭제·수정 요청은 처리하지 않음\n- 사유: SELECT 외 문장은 DB 에 보내지 않음",
            "refusal": {"kind": "sql_rejected", "reason": reason}, "sql": None, "facts": {}, "citations": [],
            "simulated": simulated,
            "trace": trace_entry("nl2sql_agent", started, f"쓰기 요청 거절: {reason} (LLM 0회·DB 0회)")})

    # 2) 범위 검사 — 카탈로그 not_answerable_yet·요청 기간(LLM 0회, DB 는 날짜 말 있을 때 고정 SQL 1회)
    coverage, cov_note = None, "날짜 말 없음"
    if scope.requested_dates(question, scope.today_in(deps.settings.display_tz)):
        table = scope.coverage_table(question)
        deps.stats["db_calls"] += 1
        cov_result = await deps.executor.execute(scope.COVERAGE_SQL[table])
        coverage = None if is_error(cov_result) else scope.parse_coverage(cov_result)
        cov_note = f"{table} 날짜 {len(coverage)}개" if coverage is not None else "기간 확인 실패 → 생략"
        if coverage is None:
            log.warning("coverage_check_skipped", extra={"table": table})
    blocked = scope.plan(question, deps.catalog, coverage, deps.settings.display_tz)
    if blocked:
        update = {"draft": "\n".join(blocked["lines"]), "sql": None, "facts": {}, "citations": [],
                  "simulated": simulated}
        if blocked["kind"] == "clarify":
            update["clarify_options"] = blocked["options"]
        else:
            update["refusal"] = {"kind": "no_evidence", "reason": blocked["reason"]}
        return Command(goto="responder", update=update | {
            "trace": trace_entry("nl2sql_agent", started, f"범위 밖 → {blocked['kind']}: {blocked['reason']} "
                                                          f"({cov_note}, LLM 0회, SQL 생성 0회)")})

    # 3) 생성 → 검사 → 실행
    out = await run_sql_pipeline(deps, question)
    if out["status"] == "rejected":
        return Command(goto="responder", update={
            "draft": f"- 거절: 만든 SQL 이 안전 검사 불통과 — 실행 안 함\n- 사유: {out['reason']}",
            "refusal": {"kind": "sql_rejected", "reason": out["reason"]}, "sql": None, "facts": {},
            "citations": [], "simulated": simulated,
            "trace": trace_entry("nl2sql_agent", started, f"검사기 거절: {out['reason']} (DB 0회)")})
    if out["status"] == "failed":
        tried = f"\n- 시도한 SQL(실행 실패): {out['sql']}" if out["sql"] else ""
        return Command(goto="responder", update={
            "draft": f"- SQL 변환 실패: {out['reason']}{tried}", "needs_review": True,
            "critique": {"passed": False, "issues": [out["reason"]]}, "sql": None, "facts": {}, "citations": [],
            "simulated": simulated,
            "trace": trace_entry("nl2sql_agent", started, f"실패: {out['reason']} (DB {out['db_calls']}회)")})

    # 4) 실행한 SQL·결과 행 수를 먼저 보냄(LLM 전) → 설명
    citation = query_citation(out["result"], out["sql"])
    first = sql_line(out["sql"], out["result"])
    emit_early([citation], first)
    text, ok = await explain(deps, question, out["result"])
    return Command(goto="critic", update={
        "draft": compose_draft(text, out["result"]), "sql": out["sql"], "streamed": first, "cited_early": True,
        "facts": {"sql": out["sql"], "result": out["result"], "rows": out["result"]["rows"]},
        "citations": [citation], "refusal": None, "simulated": simulated,
        "trace": trace_entry("nl2sql_agent", started,
                             f"SQL 실행 {out['result']['row_count']}행 (DB {out['db_calls']}회, 설명 "
                             f"{'LLM' if ok else '코드 폴백'}): {out['sql'][:200]}")})
