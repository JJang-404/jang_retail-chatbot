"""SQL 생성 — 카탈로그 + 질문 → chat-large(temperature 0) → SQL 1개 문자열.

LLM 출력은 믿지 않는다: 여기서는 SQL 을 꺼내기만 하고, 안전 판정은 checker.validate_sql 이 한다(ADR-204).
"""

from __future__ import annotations

import re

from app.agents.common import Deps, call_llm
from app.agents.nl2sql.catalog import render_catalog

SYSTEM_PROMPT = """너는 FMC 수집 모니터링 DB 의 PostgreSQL SQL 생성기다.
사용자 질문에 답하는 SELECT 문 1개만 만든다.
규칙:
1. 아래 카탈로그에 있는 테이블만 스키마 이름을 붙여 쓴다(bronze.trace, bronze.heartbeat, ops.alert).
2. SELECT 1문장만. INSERT·UPDATE·DELETE·DDL·여러 문장·세미콜론 금지.
3. 끝에 LIMIT 1000 이하를 붙인다.
4. 질문에 '어제'·'오늘'·날짜·기간이 없으면 WHERE 에 시각 조건을 넣지 않는다(데이터 전체가 대상).
5. 시각 칼럼(timestamptz)은 변환 없이 그대로 고른다. AT TIME ZONE 은 '어제'·'오늘' 비교에만 카탈로그 시간 규칙대로 쓴다.
6. 센서는 svid 숫자(카탈로그 값 목록) 또는 record->>'sensor_name', step 번호는 (record->>'step_no')::int, step 이름은 record->>'step_id' 로 비교한다.
7. 질문이 묻는 값만 고른다: 건수만 물으면 count(*) 하나, '~별'이면 그 칼럼과 집계값 둘. 별칭·설명용 칼럼을 더하지 않는다.
8. '가장 최근·마지막' 시각은 max(), '처음' 시각은 min(). ORDER BY 는 질문이 순서를 물을 때만 쓰고, SELECT DISTINCT 와 함께 쓰면 ORDER BY 칼럼이 SELECT 목록에 있어야 한다.
9. 출력은 ```sql 코드 블록 하나뿐. 설명 금지."""

_FENCE = re.compile(r"```(?:sql|SQL|postgresql)?\s*(.*?)```", re.DOTALL)
_START = re.compile(r"\b(WITH|SELECT|INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|TRUNCATE)\b", re.IGNORECASE)


def extract_sql(text: str) -> str:
    """LLM 출력에서 SQL 을 꺼낸다. 끝 세미콜론 1개는 지우되, 중간 세미콜론(다중 문장)은 남겨 검사기가 거절하게 한다."""
    m = _FENCE.search(text or "")
    body = m.group(1) if m else (text or "")
    if not m:
        s = _START.search(body)
        body = body[s.start():] if s else ""
    body = body.strip()
    while body.endswith(";"):
        body = body[:-1].rstrip()
    return body


def build_user_content(question: str, catalog: dict, error_hint: str = "") -> str:
    hint = f"\n\n[직전 SQL 실행 오류 — 고쳐서 다시 작성]\n{error_hint}" if error_hint else ""
    return f"[카탈로그]\n{render_catalog(catalog)}\n\n[질문]\n{question}{hint}"


async def generate_sql(deps: Deps, question: str, error_hint: str = "") -> tuple[str, str | None]:
    """→ (sql, 오류). SQL 을 못 꺼내면 1회 재시도."""
    err = None
    for _ in range(2):
        out = await call_llm(deps, alias=deps.settings.model_worker, system_prompt=SYSTEM_PROMPT,
                             user_content=build_user_content(question, deps.catalog, error_hint),
                             timeout_s=deps.settings.worker_timeout_s, untrusted_rule=False)
        if not out.ok:
            err = out.error
            continue
        sql = extract_sql(out.text)
        if sql:
            return sql, None
        err = "LLM 출력에서 SQL 을 찾지 못함"
    return "", err
