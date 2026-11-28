"""SQL 창 실행기 — 검사기를 통과한 SQL만, fmc_ro로, 5초·1,000행 상한(FMC-F010-AC1, ADR-204). POST /api/fmc/sql.

출처(J-6 복사 후 수정): 실습산출물/1주차/app/services/fmc-agent/app/agents/nl2sql/executor.py ``ReadOnlyExecutor``
  수정: ① 비동기(AsyncConnection) → 동기(psycopg.connect) — FastAPI 스레드풀에서 부른다(이 서비스의 다른 조회와 같음)
        ② 오류는 tool_error 대신 예외(SqlRejected·SqlFailed·UpstreamError) → main.py가 400·503으로 바꾼다
        ③ 접속 정보: FMC_RO_DSN(없으면 FMC_PG_DSN의 호스트·DB) + 계정 fmc_ro 고정 + FMC_RO_PASSWORD
        ④ 응답에 elapsed_ms·executed_sql(검사기가 다시 만든 SQL — 없던 LIMIT 1000이 붙을 수 있음)
코드로 강제하는 것(원본 E1~E6과 같음)
  E1 실행 계정은 fmc_ro 고정(READONLY_ROLE, 환경 변수로 못 바꿈) — DSN에 다른 계정이 있어도 덮어쓴다
  E2 실행 직전 validate_sql — 통과 못 하면 DB를 부르지 않는다(접속도 하지 않음)
  E3 접속 옵션 default_transaction_read_only=on·statement_timeout=5000, 트랜잭션 첫 문장 SET TRANSACTION READ ONLY
  E4 같은 트랜잭션에서 current_user = fmc_ro 확인
  E5 fetchmany(1000 + 1) → 1,000행까지, 넘침은 truncated=True
  E6 트랜잭션은 늘 ROLLBACK(force_rollback)

공식 문서 확인(R-4, 2026-11-27) — https://www.psycopg.org/psycopg3/docs/api/connections.html
- ``psycopg.connect(conninfo='', *, autocommit=False, **kwargs)`` kwargs = libpq 접속 파라미터(user·password·options·
  connect_timeout·application_name — https://www.postgresql.org/docs/current/libpq-connect.html)
- ``Connection.transaction(force_rollback=True)``, ``Connection.execute(query)`` → Cursor, ``Cursor.fetchmany(size)``,
  ``Cursor.description[i].name`` — 같은 문서(동기 API는 비동기와 이름·인자가 같다)
- 오류 ``psycopg.errors.QueryCanceled``(statement_timeout), ``psycopg.OperationalError``(접속 실패) — errors 문서
"""

from __future__ import annotations

import datetime as dt
import decimal
import logging
import time
import uuid
from typing import Callable

from .repo import UpstreamError
from .sql_checker import MAX_ROWS, validate_sql

READONLY_ROLE = "fmc_ro"
STATEMENT_TIMEOUT_MS = 5000
log = logging.getLogger("fmc_data.sql")


class SqlRejected(Exception):
    """검사기 거절(DB 호출 0) → 400 SQL_REJECTED."""

    def __init__(self, check: str, reason: str):
        super().__init__(reason)
        self.check, self.reason = check, reason


class SqlFailed(Exception):
    """DB가 실행을 거부·중단(문법 의미 오류·권한·5초 초과) → 400 SQL_ERROR / SQL_TIMEOUT."""

    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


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


def ro_conninfo(pg_dsn: str, ro_dsn: str) -> str:
    """FMC_RO_DSN이 있으면 그것, 없으면 FMC_PG_DSN에서 호스트·포트·DB만 쓴다(계정·비밀번호는 빼고 fmc_ro를 넣는다)."""
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    d = conninfo_to_dict(ro_dsn or pg_dsn)
    d.pop("password", None)
    d["user"] = READONLY_ROLE  # E1
    return make_conninfo(**d)


class ReadOnlySql:
    def __init__(self, conninfo: str, password: str = "", connect: Callable | None = None):
        self.conninfo, self.password = conninfo, password
        self._connect = connect  # 테스트: DB 호출을 세는 가짜
        self.calls = 0

    def run(self, sql: str) -> dict:
        checked = validate_sql(sql)  # E2
        if not checked["ok"]:
            raise SqlRejected(checked["error"]["code"], checked["error"]["message"])
        executed = checked["sql"]
        started = time.perf_counter()
        self.calls += 1
        conn = self._open()
        try:
            with conn.transaction(force_rollback=True):  # E6
                conn.execute("SET TRANSACTION READ ONLY")  # E3
                conn.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
                who = conn.execute("SELECT current_user").fetchone()
                if not who or who[0] != READONLY_ROLE:  # E4
                    raise SqlFailed("SQL_ERROR", "세션 계정이 fmc_ro가 아님 — 실행하지 않음")
                cur = conn.execute(executed)
                columns = [d.name for d in (cur.description or [])]
                fetched = cur.fetchmany(MAX_ROWS + 1)  # E5
        except SqlFailed:
            raise
        except Exception as exc:  # psycopg.Error — 지연 import라 넓게 받고 종류로 나눈다
            raise self._translate(exc) from exc
        finally:
            conn.close()
            log.info("sql_call", extra={"duration_ms": int((time.perf_counter() - started) * 1000)})
        truncated = len(fetched) > MAX_ROWS
        rows = [[_jsonable(v) for v in r] for r in fetched[:MAX_ROWS]]
        return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1), "executed_sql": executed,
                "limit_added": checked["limit_added"]}

    def _open(self):
        kwargs = {"connect_timeout": 5, "application_name": "fmc-data-sql",
                  "options": f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT_MS}"}  # E3
        if self.password:
            kwargs["password"] = self.password
        if self._connect is not None:
            return self._connect(self.conninfo, **kwargs)
        import psycopg

        try:
            return psycopg.connect(self.conninfo, **kwargs)
        except psycopg.Error as e:
            raise UpstreamError(f"fmc_ro 접속 실패: {type(e).__name__}") from e

    @staticmethod
    def _translate(exc: Exception) -> Exception:
        try:
            import psycopg
        except ImportError:  # pragma: no cover
            return SqlFailed("SQL_ERROR", str(exc)[:160])
        if isinstance(exc, psycopg.errors.QueryCanceled):
            return SqlFailed("SQL_TIMEOUT", "5초 안에 끝나지 않아 중단(statement_timeout)")
        if isinstance(exc, psycopg.OperationalError):
            return UpstreamError(f"fmc_ro 실행 중 연결 오류: {type(exc).__name__}")
        if isinstance(exc, psycopg.Error):
            msg = (getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)).splitlines()[0][:160]
            return SqlFailed("SQL_ERROR", f"{type(exc).__name__}: {msg}")
        return exc
