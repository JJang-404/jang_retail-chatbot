"""읽기 전용 실행기 `execute_readonly` — 검사기를 통과한 SQL 만, fmc_ro 로, 5초·1,000행 상한(FMC-F004-AC3, ADR-204).

코드로 강제하는 것(역할 기본값 default_transaction_read_only·statement_timeout 과 별개로 한 번 더)
  E1 설정 계정이 fmc_ro 가 아니면 접속하지 않는다(READONLY_ROLE 은 환경 변수로 바꿀 수 없음)
  E2 실행 직전 validate_sql 을 다시 부른다 — 통과 못 하면 DB 를 부르지 않는다(호출자가 검사를 빠뜨려도 안전)
  E3 접속 옵션 `-c default_transaction_read_only=on -c statement_timeout=5000`, 트랜잭션 첫 문장 `SET TRANSACTION READ ONLY`
  E4 같은 트랜잭션에서 `current_user` = fmc_ro 확인, 아니면 실행하지 않는다
  E5 fetchmany(1000 + 1) → 1,000행까지만 돌려주고 넘침은 truncated=True, 전체 대기 상한 asyncio 6초
  E6 트랜잭션은 항상 ROLLBACK(읽기만 하므로 커밋할 것이 없다)
오류는 예외 대신 tool_error 형식으로 돌려준다(W1-P3-04 §5).

공식 문서 확인(R-4, 2026-11-27)
- `await psycopg.AsyncConnection.connect(conninfo='', *, autocommit=False, **kwargs)` — kwargs 는 libpq 접속 파라미터
  — https://www.psycopg.org/psycopg3/docs/api/connections.html
- `options`·`connect_timeout` 은 libpq 파라미터 — https://www.postgresql.org/docs/current/libpq-connect.html
- `conn.transaction(force_rollback=True)` 컨텍스트, `await conn.execute(query, params=None)` → AsyncCursor,
  `await cur.fetchmany(size)` — 위 psycopg 문서. params 없이 부르면 `%` 문자(LIKE '%x%')를 자리표시자로 해석하지 않는지는
  문서에서 찾지 못해 실DB 로 확인했다(W1-P4-04_검증.md, 평가셋 LIKE 문항).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import decimal
import logging
import time
import uuid

from app.agents.nl2sql.checker import MAX_ROWS, validate_sql
from app.config import READONLY_ROLE, Settings
from app.tools.http import tool_error

log = logging.getLogger("nl2sql")
STATEMENT_TIMEOUT_MS = 5000


def _jsonable(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return value.total_seconds()
    if isinstance(value, (uuid.UUID, bytes, memoryview)):
        return str(value)
    return value


class ReadOnlyExecutor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.calls = 0

    async def execute(self, sql: str) -> dict:
        s = self.settings
        if s.pg_user != READONLY_ROLE:  # E1
            return tool_error("FORBIDDEN_ROLE", f"execute_readonly: 실행 계정은 {READONLY_ROLE} 만 허용", False)
        checked = validate_sql(sql)  # E2
        if not checked["ok"]:
            return tool_error("SQL_REJECTED", f"execute_readonly: {checked['error']['message']}", False)
        try:
            return await asyncio.wait_for(self._run(checked["sql"]), timeout=STATEMENT_TIMEOUT_MS / 1000 + 1.0)
        except TimeoutError:
            return tool_error("TIMEOUT", "execute_readonly: 5초 안에 끝나지 않음", True)

    async def _run(self, sql: str) -> dict:
        import psycopg  # 지연 import — 단위 테스트(가짜 실행기)는 드라이버를 부르지 않는다

        s = self.settings
        self.calls += 1
        started = time.perf_counter()
        try:
            conn = await psycopg.AsyncConnection.connect(
                host=s.pg_host, port=s.pg_port, dbname=s.pg_db, user=s.pg_user, password=s.pg_password or None,
                connect_timeout=5, application_name="fmc-agent-nl2sql",
                options=f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT_MS}",  # E3
            )
        except psycopg.Error as exc:
            return tool_error("UPSTREAM_ERROR", f"execute_readonly: DB 접속 실패({type(exc).__name__})", True)
        try:
            async with conn.transaction(force_rollback=True):  # E6
                await conn.execute("SET TRANSACTION READ ONLY")  # E3
                await conn.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
                who = await (await conn.execute("SELECT current_user")).fetchone()
                if not who or who[0] != READONLY_ROLE:  # E4
                    return tool_error("FORBIDDEN_ROLE", "execute_readonly: 세션 계정이 fmc_ro 가 아님", False)
                cur = await conn.execute(sql)
                columns = [d.name for d in (cur.description or [])]
                fetched = await cur.fetchmany(MAX_ROWS + 1)  # E5
            truncated = len(fetched) > MAX_ROWS
            rows = [[_jsonable(v) for v in r] for r in fetched[:MAX_ROWS]]
            return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated}
        except psycopg.errors.QueryCanceled:
            return tool_error("TIMEOUT", "execute_readonly: statement_timeout 5초 초과", True)
        except psycopg.Error as exc:
            msg = (getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)).splitlines()[0][:160]
            return tool_error("SQL_ERROR", f"execute_readonly: {type(exc).__name__}: {msg}", False)
        finally:
            await conn.close()
            log.info("db_call", extra={"duration_ms": int((time.perf_counter() - started) * 1000)})
