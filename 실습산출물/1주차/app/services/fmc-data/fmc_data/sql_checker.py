"""SQL 검사기 — fmc-agent 검사기를 그대로 복사(같은 규칙: SELECT 1문장·허용 스키마 bronze·silver·gold·ops·LIMIT ≤ 1,000).

출처(J-6 복사): 실습산출물/1주차/app/services/fmc-agent/app/agents/nl2sql/checker.py (2026-11-27). 로직은 글자 그대로,
이 머리 주석만 바꿨다. 쓰는 곳: POST /api/fmc/sql(FMC-F010-AC1, SQL 창). 검사에 걸리면 DB를 부르지 않는다.
원본 머리 주석(검사 순서 C1~C7, 공식 문서 확인 R-4)은 아래 그대로 둔다.

SQL 검사기 `validate_sql` — 쓰기 차단은 프롬프트가 아니라 코드(ADR-204, FMC-F004-AC2·AC3).

검사 순서(하나라도 걸리면 ok=False, DB 를 부르지 않는다)
  C1 빈 문자열·파싱 실패
  C2 문장 수 ≠ 1 (다중 문장)
  C3 최상위가 SELECT(또는 SELECT 끼리의 UNION·INTERSECT·EXCEPT)가 아님
  C4 트리 어디든 쓰기·DDL·권한·잠금 노드(INSERT·UPDATE·DELETE·MERGE·CREATE·DROP·ALTER·TRUNCATE·COPY·GRANT·
     SELECT INTO·FOR UPDATE·파싱 불가 명령 등)가 있음 — `WITH d AS (DELETE …) SELECT` 같은 데이터 변경 CTE 포함
  C5 허용 스키마(bronze·silver·gold·ops) 밖 테이블, 스키마 없는 테이블(CTE 이름 제외), 다른 DB 접두(db.schema.t),
     FROM 절 테이블 함수
  C6 위험 함수(pg_*·lo_*·dblink·set_config·nextval 등)
  C7 LIMIT 가 정수 상수가 아니거나 1,000 초과 — 없으면 LIMIT 1000 을 붙인다
통과하면 sqlglot 이 다시 만든 SQL(검사한 트리 그대로)을 돌려준다 → 실행기는 이 SQL 만 실행한다(검사·실행 불일치 방지).

공식 문서 확인(R-4, 2026-11-27) — https://sqlglot.com/sqlglot.html
- `sqlglot.parse(sql, read="postgres") -> list[Expr | None]` (문장마다 트리 하나), 문법 오류는 `sqlglot.errors.ParseError`
- `tree.find_all(exp.Table)`, `tree.sql(dialect="postgres")`
- `exp.Table.db`(스키마)·`.catalog`(DB) 속성과 `Select.limit()`·`args["limit"]`·`exp.SetOperation` 은 문서 본문에 없어
  설치본 sqlglot 30.31.0 에서 직접 확인했다(W1-P4-04_검증.md §2 '검사기 탐침').
"""

from __future__ import annotations

import logging

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

ALLOWED_SCHEMAS = frozenset({"bronze", "silver", "gold", "ops"})
MAX_ROWS = 1000

_FORBIDDEN_NODE_NAMES = ("Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "TruncateTable",
                         "Command", "Copy", "Grant", "Revoke", "Into", "Lock", "Set", "Pragma", "Use",
                         "Transaction", "Commit", "Rollback", "LoadData", "Analyze", "Kill", "Describe")
FORBIDDEN_NODES = tuple(t for t in (getattr(exp, n, None) for n in _FORBIDDEN_NODE_NAMES) if isinstance(t, type))
FORBIDDEN_FUNC_PREFIX = ("pg_", "lo_", "dblink", "txid_")
FORBIDDEN_FUNCS = {"set_config", "current_setting", "nextval", "setval", "currval", "lastval", "query_to_xml",
                   "table_to_xml", "cursor_to_xml", "query_to_xml_and_xmlschema", "version", "inet_server_addr"}

logging.getLogger("sqlglot").setLevel(logging.ERROR)  # 'Falling back to parsing as a Command' 경고 소음 제거


def _reject(code: str, message: str) -> dict:
    return {"ok": False, "sql": None, "error": {"code": code, "message": message}}


def _func_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name or "").lower()
    try:
        return node.sql_name().lower()
    except Exception:
        return type(node).__name__.lower()


def validate_sql(sql: str, allowed_schemas: frozenset[str] = ALLOWED_SCHEMAS, max_rows: int = MAX_ROWS) -> dict:
    """→ {"ok": True, "sql": 실행할 SQL, "limit_added": bool} 또는 {"ok": False, "error": {code, message}}"""
    if not isinstance(sql, str) or not sql.strip():
        return _reject("EMPTY", "SQL 이 비어 있음")
    try:
        trees = [t for t in sqlglot.parse(sql, read="postgres") if t is not None]
    except SqlglotError as exc:
        return _reject("PARSE_ERROR", f"SQL 파싱 실패: {str(exc).splitlines()[0][:120]}")
    if len(trees) != 1:
        return _reject("MULTI_STATEMENT", f"SELECT 1문장이 아님(문장 {len(trees)}개)")
    tree = trees[0]

    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        kind = tree.key.upper() if isinstance(tree, exp.Expr) else type(tree).__name__
        if isinstance(tree, exp.Command):
            kind = str(tree.this).upper()
        return _reject("NOT_SELECT", f"SELECT 1문장이 아님({kind})")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return _reject("WRITE_OR_DDL", f"읽기 전용 위반 구문({type(node).__name__.upper()})")
        if isinstance(node, exp.Func):
            name = _func_name(node)
            if name in FORBIDDEN_FUNCS or name.startswith(FORBIDDEN_FUNC_PREFIX):
                return _reject("FORBIDDEN_FUNCTION", f"허용하지 않는 함수({name})")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            return _reject("TABLE_FUNCTION", "FROM 절 테이블 함수는 허용하지 않음")
        schema, name = (table.db or "").lower(), (table.name or "").lower()
        if table.catalog:
            return _reject("OUT_OF_SCHEMA", f"다른 DB 접두 허용 안 함({table.catalog}.{schema}.{name})")
        if not schema:
            if name in cte_names:
                continue
            return _reject("OUT_OF_SCHEMA", f"스키마 없는 테이블({name}) — bronze·silver·gold·ops 접두 필요")
        if schema not in allowed_schemas:
            return _reject("OUT_OF_SCHEMA", f"허용 스키마 밖({schema}.{name})")

    limit = tree.args.get("limit")
    limit_added = False
    if limit is None:
        tree = tree.limit(max_rows)
        limit_added = True
    else:
        value = limit.expression if isinstance(limit, exp.Limit) else limit
        if not (isinstance(value, exp.Literal) and value.is_int):
            return _reject("LIMIT", "LIMIT 는 정수 상수여야 함")
        if int(value.this) > max_rows:
            return _reject("LIMIT", f"LIMIT {value.this} > {max_rows}")
    if tree.args.get("offset") is not None and not isinstance(tree.args["offset"].expression, exp.Literal):
        return _reject("LIMIT", "OFFSET 는 상수여야 함")

    return {"ok": True, "sql": tree.sql(dialect="postgres"), "limit_added": limit_added}
