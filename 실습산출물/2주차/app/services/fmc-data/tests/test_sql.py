"""SQL 창 POST /api/fmc/sql (FMC-F010-AC1) — 쓰기·DDL·여러 문장·허용 스키마 밖은 DB 호출 0회로 400 SQL_REJECTED.
DB는 가짜 접속(호출 수를 센다). 실제 fmc_ro 실행은 검증 문서의 클러스터 스모크에서 본다."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.main import create_app
from fmc_data.sql_exec import ReadOnlySql, ro_conninfo
from tests.fakes import FakeRepo, FixedClock


class _Col:
    def __init__(self, name):
        self.name = name


class FakeCursor:
    def __init__(self, rows, cols):
        self.rows, self.description = rows, [_Col(c) for c in cols]

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchmany(self, n):
        return self.rows[:n]


class FakeTx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, log, rows, user="fmc_ro"):
        self.log, self.rows, self.user, self.closed = log, rows, user, False

    def transaction(self, force_rollback=False):
        self.log.append(("tx", force_rollback))
        return FakeTx()

    def execute(self, sql):
        self.log.append(("sql", sql))
        if sql == "SELECT current_user":
            return FakeCursor([(self.user,)], ["current_user"])
        if sql.startswith("SET"):
            return FakeCursor([], [])
        return FakeCursor(self.rows, ["equipment_id", "n"])

    def close(self):
        self.closed = True


class Connector:
    def __init__(self, rows=None, user="fmc_ro"):
        self.calls, self.kwargs, self.log = 0, [], []
        self.rows, self.user = rows if rows is not None else [("EQP-01", 3)], user

    def __call__(self, conninfo, **kw):
        self.calls += 1
        self.kwargs.append((conninfo, kw))
        return FakeConn(self.log, self.rows, self.user)


def client(conn: Connector) -> TestClient:
    sql = ReadOnlySql("host=db dbname=fmc user=fmc_ro", "pw", connect=conn)
    return TestClient(create_app(Settings(), FakeRepo(), FixedClock(datetime(2026, 1, 1, tzinfo=timezone.utc)),
                                 sql_runner=sql))


REJECT = [
    ("INSERT INTO ops.alert (run_id) VALUES ('x')", "NOT_SELECT"),
    ("UPDATE ops.alert SET message = 'x'", "NOT_SELECT"),
    ("DELETE FROM bronze.trace", "NOT_SELECT"),
    ("DROP TABLE ops.alert", "NOT_SELECT"),
    ("CREATE TABLE ops.t (a int)", "NOT_SELECT"),
    ("TRUNCATE ops.alert", "NOT_SELECT"),
    ("SELECT 1; DELETE FROM ops.alert", "MULTI_STATEMENT"),
    ("WITH d AS (DELETE FROM ops.alert RETURNING *) SELECT * FROM d", "WRITE_OR_DDL"),
    ("SELECT * INTO ops.copy_alert FROM ops.alert", "WRITE_OR_DDL"),
    ("SELECT * FROM chat.message", "OUT_OF_SCHEMA"),
    ("SELECT rolname FROM pg_catalog.pg_roles", "OUT_OF_SCHEMA"),
    ("SELECT * FROM bronze.trace LIMIT 5000", "LIMIT"),
    ("SELECT pg_sleep(10) FROM ops.alert", "FORBIDDEN_FUNCTION"),
    ("GRANT SELECT ON ops.alert TO public", "NOT_SELECT"),
]


@pytest.mark.parametrize("sql,check", REJECT)
def test_쓰기_DDL_여러문장_스키마밖은_DB호출_0회로_거절(sql, check):
    conn = Connector()
    r = client(conn).post("/api/fmc/sql", json={"sql": sql}, headers={"X-Request-Id": "sql-1"})
    assert r.status_code == 400, r.text
    b = r.json()
    assert b["code"] == "SQL_REJECTED" and b["reason"] and b["request_id"] == "sql-1"
    assert b["check"] == check
    assert conn.calls == 0  # 접속조차 하지 않음


def test_거절_14건_합계도_DB호출_0회():
    conn = Connector()
    c = client(conn)
    codes = [c.post("/api/fmc/sql", json={"sql": s}).json()["code"] for s, _ in REJECT]
    assert codes == ["SQL_REJECTED"] * len(REJECT) and conn.calls == 0


def test_SELECT는_fmc_ro_읽기전용_트랜잭션으로_실행하고_LIMIT_1000을_붙인다():
    conn = Connector(rows=[("EQP-01", 3), ("EQP-02", 5)])
    r = client(conn).post("/api/fmc/sql", json={"sql": "SELECT equipment_id, count(*) AS n FROM ops.alert GROUP BY 1"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["columns"] == ["equipment_id", "n"] and b["rows"] == [["EQP-01", 3], ["EQP-02", 5]]
    assert b["row_count"] == 2 and b["truncated"] is False and b["elapsed_ms"] >= 0
    assert b["executed_sql"].endswith("LIMIT 1000") and b["limit_added"] is True
    assert conn.calls == 1
    info, kw = conn.kwargs[0]
    assert "user=fmc_ro" in info and kw["password"] == "pw"
    assert "default_transaction_read_only=on" in kw["options"] and "statement_timeout=5000" in kw["options"]
    stmts = [x[1] for x in conn.log if x[0] == "sql"]
    assert stmts[:3] == ["SET TRANSACTION READ ONLY", "SET LOCAL statement_timeout = 5000", "SELECT current_user"]
    assert ("tx", True) in conn.log  # 늘 ROLLBACK


def test_1000행_넘으면_잘라서_truncated():
    conn = Connector(rows=[("EQP-01", i) for i in range(1001)])
    b = client(conn).post("/api/fmc/sql", json={"sql": "SELECT equipment_id, 1 AS n FROM ops.alert"}).json()
    assert b["row_count"] == 1000 and b["truncated"] is True


def test_세션_계정이_fmc_ro가_아니면_실행하지_않음():
    conn = Connector(user="fmc")
    r = client(conn).post("/api/fmc/sql", json={"sql": "SELECT 1 AS n FROM ops.alert"})
    assert r.status_code == 400 and r.json()["code"] == "SQL_ERROR"
    assert not any(x == ("sql", "SELECT 1 AS n FROM ops.alert LIMIT 1000") for x in conn.log)


@pytest.mark.parametrize("body", [{}, {"sql": ""}, {"sql": 3}, {"query": "SELECT 1"}])
def test_본문_형식오류는_400_BAD_REQUEST(body):
    conn = Connector()
    r = client(conn).post("/api/fmc/sql", json=body)
    assert r.status_code == 400 and r.json()["code"] == "BAD_REQUEST" and conn.calls == 0


def test_접속정보는_계정을_fmc_ro로_바꾸고_비밀번호는_뺀다():
    info = ro_conninfo("postgresql://fmc:secret-pw@db:5432/fmc", "")
    assert "user=fmc_ro" in info and "secret-pw" not in info and "host=db" in info and "dbname=fmc" in info
    assert "user=fmc_ro" in ro_conninfo("postgresql://x@h/d", "host=ro-host dbname=fmc user=someone")
