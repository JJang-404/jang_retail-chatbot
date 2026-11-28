"""스키마 브라우저 GET /api/fmc/schema/** (W1-P3-06 G) — pandas식 head·info·describe·value_counts.

DB는 가짜: 목록 조회(S3)는 고정 응답, 데이터 조회(S1)는 진짜 ReadOnlySql(검사기 + fmc_ro 확인)에 가짜 접속을 꽂아
생성 SQL이 SQL 창 검사기를 통과하는지·읽기 전용 경계를 지키는지 본다. 실제 PostgreSQL 실행은 검증 문서 §3(라이브 스택).
"""

from datetime import datetime, timezone

import pytest
import yaml
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.main import create_app
from fmc_data.schema_browser import COLUMNS_SQL, KEYS_SQL, PK_SQL, RELTUPLES_SQL, SCHEMATA_SQL, SchemaBrowser
from fmc_data.sql_checker import validate_sql
from fmc_data.sql_exec import ReadOnlySql
from tests.conftest import CONTRACT
from tests.fakes import FakeRepo, FixedClock
from tests.openapi_check import validate

T = "timestamp with time zone"
COLS = [("bronze", "trace", "BASE TABLE", c, t, n) for c, t, n in [
    ("collect_id", "text", "NO"), ("equipment_id", "text", "NO"), ("svid", "integer", "NO"),
    ("value", "double precision", "YES"), ("event_ts", T, "NO"), ("received_ts", T, "NO"),
    ("ingested_ts", T, "NO"), ("run_id", "text", "NO"), ("record", "jsonb", "NO")]] + \
    [("ops", "alert", "BASE TABLE", c, t, n) for c, t, n in [
        ("alert_id", "bigint", "NO"), ("run_id", "text", "NO"), ("at_ts", T, "NO"), ("equipment_id", "text", "NO"),
        ("hop_id", "text", "YES"), ("from_state", "text", "NO"), ("to_state", "text", "NO"), ("message", "text", "NO")]]
KEYS = [("sensor_name", ["string"], 200, "HTR_PV"), ("slot_no", ["number"], 200, "3"), ("svid", ["number"], 200, "1004"),
        ("source", ["object"], 200, '{"kind": "simulator"}'), ("sent_ts", ["string"], 200, "2026-11-27T13:00:00Z"),
        ("layer_no", ["null"], 200, None)]
CATALOG = {"bronze.trace": {"description": "센서 값 원본", "columns": [{"name": "svid", "description": "센서 ID", "example": 2002}],
                            "jsonb_keys": {"record": [{"key": "sensor_name", "type": "text", "example": "SIH4_FLOW"},
                                                      {"key": "lot_id", "type": "text", "example": "LOT-07-0001"}]}}}


class Trusted:
    """목록 조회 가짜 — 고정 SQL을 알아보고 행을 돌려준다(호출 수를 센다)."""

    def __init__(self, trace_rows=1200):
        self.calls, self.sqls, self.trace_rows = 0, [], trace_rows

    def __call__(self, stmts):
        self.calls += 1
        out = []
        for sql, params in stmts:
            self.sqls.append(sql)
            if sql == COLUMNS_SQL:
                out.append(COLS)
            elif sql == SCHEMATA_SQL:
                out.append([("bronze",), ("gold",), ("ops",), ("silver",)])
            elif sql == RELTUPLES_SQL:
                out.append([("bronze", "trace", self.trace_rows), ("ops", "alert", -1)])
            elif sql == PK_SQL:
                out.append([("bronze", "trace", "run_id"), ("bronze", "trace", "collect_id"), ("ops", "alert", "alert_id")])
            elif "jsonb_each" in sql:
                assert "FROM bronze.trace WHERE run_id = '" in sql and "LIMIT 200" in sql
                out.append(KEYS)
            else:
                raise AssertionError(sql)
        return out


class _Col:
    def __init__(self, name):
        self.name = name


class Cur:
    def __init__(self, cols, rows):
        self.description, self.rows = [_Col(c) for c in cols], rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchmany(self, n):
        return self.rows[:n]


class Tx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Conn:
    def __init__(self, owner):
        self.o = owner

    def transaction(self, force_rollback=False):
        self.o.rollback.append(force_rollback)
        return Tx()

    def execute(self, sql):
        if sql == "SELECT current_user":
            return Cur(["current_user"], [("fmc_ro",)])
        if sql.startswith("SET"):
            return Cur([], [])
        self.o.data_sqls.append(sql)
        return self.o.answer(sql)

    def close(self):
        pass


class Db:
    """데이터 조회 가짜 접속 — SQL 모양을 보고 그럴듯한 결과를 준다."""

    def __init__(self):
        self.calls, self.data_sqls, self.rollback, self.kwargs = 0, [], [], []

    def __call__(self, conninfo, **kw):
        self.calls += 1
        self.kwargs.append((conninfo, kw))
        return Conn(self)

    @staticmethod
    def answer(sql):
        if sql.startswith("SELECT (SELECT COUNT(*)"):
            return Cur(["bronze_trace", "ops_alert"], [(1180, 16)])
        if '"(전체 행)"' in sql:
            n = sql.count(" AS ")
            return Cur(["(전체 행)"] + [f"c{i}" for i in range(n - 1)], [tuple([100] + [100 if i % 2 == 0 else 90 for i in range(n - 1)])])
        if "|count" in sql and "PERCENTILE_CONT" in sql:
            labels = [p.split("|")[0].strip('"') for p in sql.split(" AS ")[1:] if "|count" in p.split(",")[0]]
            cols = [f"{lbl}|{s}" for lbl in labels for s in ("count", "mean", "std", "min", "25%", "50%", "75%", "max")]
            return Cur(cols, [tuple([100, 50.5, 2.0, 1.0, 40.0, 50.0, 60.0, 99.0] * len(labels))])
        if '|top"' in sql:
            lbl = sql.split('s."count" AS "')[1].split("|")[0]
            return Cur([f"{lbl}|count", f"{lbl}|unique", f"{lbl}|top", f"{lbl}|freq"], [(100, 11, "HTR_PV", 12)])
        if '"proportion"' in sql:
            return Cur(["record.sensor_name", "count", "proportion"], [("HTR_PV", 12, 0.12), ("APC_POS", 10, 0.1)])
        if sql.startswith("SELECT collect_id"):
            cols = [c.split(" AS ")[-1].strip('"') for c in sql.split(" FROM ")[0][7:].split(", ")]
            return Cur(cols, [tuple(f"v{i}" for i in range(len(cols)))] * 3)
        if sql.startswith("SELECT alert_id"):
            return Cur(["alert_id", "run_id", "at_ts"], [(1, "live", datetime(2026, 11, 27, tzinfo=timezone.utc))])
        raise AssertionError(sql)


@pytest.fixture()
def env():
    db, tr = Db(), Trusted()
    ro = ReadOnlySql("host=db dbname=fmc user=fmc_ro", "pw", connect=db)
    browser = SchemaBrowser(ro, catalog=CATALOG, trusted=tr)
    app = create_app(Settings(), FakeRepo(), FixedClock(datetime(2026, 1, 1, tzinfo=timezone.utc)), sql_runner=ro,
                     schema_browser=browser)
    return TestClient(app), db, tr


def _all_sql_safe(db):
    for sql in db.data_sqls:
        chk = validate_sql(sql)
        assert chk["ok"] and chk["sql"] == sql, (sql, chk)  # 실행한 SQL = 검사기가 다시 만든 SQL(SQL 창에 붙여도 같음)
    assert all(db.rollback) and all("user=fmc_ro" in info for info, _ in db.kwargs)


def test_schema_표_열_jsonb키_행수_빈스키마(env):
    c, db, tr = env
    b = c.get("/api/fmc/schema").json()
    assert b["run_id"] == "live" and b["empty_schemas"] == ["gold", "silver"]
    names = [t["name"] for t in b["tables"]]
    assert names == ["bronze.trace", "ops.alert"]
    trace = b["tables"][0]
    assert trace["description"] == "센서 값 원본" and trace["approx_rows"] == 1200 and trace["run_rows"] == 1180
    assert trace["primary_key"] == ["run_id", "collect_id"] and trace["time_column"] == "received_ts"
    svid = next(x for x in trace["columns"] if x["name"] == "svid")
    assert svid == {"name": "svid", "type": "integer", "dtype": "int32", "kind": "numeric", "nullable": False,
                    "description": "센서 ID", "example": 2002}
    keys = [k["key"] for k in trace["jsonb_keys"]["record"]]
    assert keys[:2] == ["sensor_name", "lot_id"]  # 카탈로그 순서 먼저(설명이 있는 키)
    assert set(keys) >= {"slot_no", "source", "sent_ts"}
    sn = trace["jsonb_keys"]["record"][0]
    assert sn["path"] == "record.sensor_name" and sn["sql"] == "record ->> 'sensor_name'" and sn["example"] == "HTR_PV"
    assert b["tables"][1]["approx_rows"] is None  # reltuples -1 = 아직 ANALYZE 전
    assert "run_id = 'live'" in b["executed_sql"]
    _all_sql_safe(db)


def test_head_최신순_jsonb키를_열로_펼침(env):
    c, db, _ = env
    b = c.get("/api/fmc/schema/bronze.trace/head?n=5").json()
    sql = b["executed_sql"]
    assert sql.startswith("SELECT collect_id, equipment_id, svid, value,")
    assert "record ->> 'sensor_name' AS \"record.sensor_name\"" in sql and "record ->> 'slot_no'" in sql
    assert "'source'" not in sql and "record ->> 'svid'" not in sql and "'layer_no'" not in sql  # 객체·중복·전부 null 키 제외
    assert sql.endswith("WHERE run_id = 'live' ORDER BY received_ts DESC LIMIT 5")
    assert b["result"]["columns"][-1].startswith("record.") and b["row_count"] == 3
    assert 'df.sort_values("received_ts", ascending=False).head(5)' in b["pandas"]
    assert "json_normalize" in b["pandas"] and "TOP (5)" in b["mssql_oracle_note"] and "FETCH FIRST 5" in b["mssql_oracle_note"]
    assert "JSON_VALUE" in b["mssql_oracle_note"]
    _all_sql_safe(db)


def test_head_큰표는_최근_120초_창_먼저_부족하면_전체(env):
    c, db, tr = env
    tr.trace_rows = 200_000  # 추정 행 수가 크면 최근 창(인덱스 skip scan)부터
    b = c.get("/api/fmc/schema/bronze.trace/head?n=3").json()  # 가짜 결과 3행 = n → 창 결과 그대로
    assert "received_ts >= CURRENT_TIMESTAMP - INTERVAL '120 SECONDS'" in b["executed_sql"] and b["window_s"] == 120
    assert "pd.Timedelta(seconds=120)" in b["pandas"] and "DATEADD(second, -120" in b["mssql_oracle_note"]
    assert len(db.data_sqls) == 1
    b2 = c.get("/api/fmc/schema/bronze.trace/head?n=10").json()  # 창 안 3행 < 10 → 창 없이 다시
    assert b2["window_s"] is None and "INTERVAL" not in b2["executed_sql"] and len(db.data_sqls) == 3
    _all_sql_safe(db)


def test_info_열별_NonNull_Null_dtype(env):
    c, db, _ = env
    b = c.get("/api/fmc/schema/bronze.trace/info").json()
    assert b["rows_total"] == 100 and b["pandas"].endswith("df.info()")
    first = b["columns_info"][0]
    assert first == {"column": "collect_id", "source": "column", "pg_type": "text", "dtype": "object", "non_null": 100, "null": 0}
    assert b["columns_info"][1]["null"] == 10
    assert any(x["source"] == "jsonb" and x["column"] == "record.sensor_name" for x in b["columns_info"])
    assert b["result"]["columns"] == ["#", "열", "Non-Null Count", "Null", "Dtype", "PG 타입"]
    _all_sql_safe(db)


def test_describe_숫자_한열과_전체(env):
    c, db, _ = env
    b = c.get("/api/fmc/schema/bronze.trace/describe?column=value").json()
    assert b["kind"] == "numeric" and b["result"]["columns"] == ["", "value"]
    assert [r[0] for r in b["result"]["rows"]] == ["count", "mean", "std", "min", "25%", "50%", "75%", "max"]
    assert b["stats"][0]["mean"] == 50.5 and "PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY value)" in b["executed_sql"]
    assert b["pandas"].endswith('df["value"].describe()') and "OVER" in b["mssql_oracle_note"]
    allb = c.get("/api/fmc/schema/bronze.trace/describe").json()
    assert allb["result"]["columns"] == ["", "svid", "value"] and 'df[["svid", "value"]].describe()' in allb["pandas"]
    num_key = c.get("/api/fmc/schema/bronze.trace/describe?column=record.slot_no").json()
    assert "CAST((record ->> 'slot_no') AS DOUBLE PRECISION)" in num_key["executed_sql"]
    _all_sql_safe(db)


def test_describe_글자열_top_freq(env):
    c, db, _ = env
    b = c.get("/api/fmc/schema/bronze.trace/describe?column=record.sensor_name").json()
    assert b["kind"] == "text" and b["stats"] == [{"column": "record.sensor_name", "count": 100, "unique": 11,
                                                   "top": "HTR_PV", "freq": 12}]
    assert "LEFT JOIN m ON TRUE" in b["executed_sql"] and "ON 1 = 1" in b["mssql_oracle_note"]
    _all_sql_safe(db)


def test_value_counts_jsonb키(env):
    c, db, _ = env
    b = c.get("/api/fmc/schema/bronze.trace/value_counts?column=record.sensor_name&top=5").json()
    sql = b["executed_sql"]
    assert "GROUP BY record ->> 'sensor_name'" in sql and sql.endswith("LIMIT 5")
    assert "record ->> 'sensor_name' IS NOT NULL" in sql and "run_id = 'live'" in sql
    assert b["result"]["rows"][0] == ["HTR_PV", 12, 0.12]
    assert b["pandas"].endswith('df["record.sensor_name"].value_counts().head(5)  # 비율: value_counts(normalize=True)')
    _all_sql_safe(db)


def test_ops_alert_head_시각열_at_ts(env):
    c, db, _ = env
    b = c.get("/api/fmc/schema/ops.alert/head?run_id=e2e-sample").json()
    assert b["executed_sql"].endswith("WHERE run_id = 'e2e-sample' ORDER BY at_ts DESC LIMIT 10")
    assert b["result"]["rows"][0][2] == "2026-11-27T00:00:00+00:00"
    _all_sql_safe(db)


@pytest.mark.parametrize("url,code", [
    ("/api/fmc/schema/chat.message/head", 400),             # 허용 스키마 밖 — 경로 형식에서 거절
    ("/api/fmc/schema/bronze.nope/head", 404),              # 목록에 없는 표
    ("/api/fmc/schema/bronze.trace;drop/head", 400),
    ("/api/fmc/schema/bronze.trace/describe?column=nope", 400),
    ("/api/fmc/schema/bronze.trace/describe?column=value;DELETE", 400),
    ("/api/fmc/schema/bronze.trace/value_counts?column=record.nope", 400),
    ("/api/fmc/schema/bronze.trace/value_counts?column=record", 400),     # jsonb 통째는 안 됨
    ("/api/fmc/schema/bronze.trace/value_counts", 400),                   # column 필수
    ("/api/fmc/schema/bronze.trace/head?run_id=x'%20OR%201=1--", 400),
    ("/api/fmc/schema/bronze.trace/head?n=101", 400),
    ("/api/fmc/schema/bronze.trace/value_counts?column=svid&top=0", 400),
    ("/api/fmc/schema/bronze.trace/describe?column=svid&column=record.sensor_name", 200),  # 마지막 값 하나만 씀
])
def test_잘못된_표_열_run_id는_데이터_조회_0회로_거절(env, url, code):
    c, db, _ = env
    r = c.get(url)
    assert r.status_code == code, r.text
    if code != 200:
        assert r.json()["code"] in ("BAD_REQUEST", "NOT_FOUND") and db.data_sqls == []


def test_목록은_60초_캐시(env):
    c, _, tr = env
    c.get("/api/fmc/schema/bronze.trace/info")
    c.get("/api/fmc/schema/bronze.trace/head")
    assert tr.calls == 2  # 첫 요청에서 목록 1회 + jsonb 키 1회, 두 번째 요청은 캐시
    assert KEYS_SQL.split("\n")[0] in "\n".join(tr.sqls)


@pytest.fixture(scope="module")
def spec():
    if not CONTRACT.exists():
        pytest.skip(f"계약 없음: {CONTRACT}")
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path,url,code", [
    ("/api/fmc/schema", "/api/fmc/schema", 200),
    ("/api/fmc/schema/{table}/head", "/api/fmc/schema/bronze.trace/head", 200),
    ("/api/fmc/schema/{table}/head", "/api/fmc/schema/bronze.nope/head", 404),
    ("/api/fmc/schema/{table}/info", "/api/fmc/schema/bronze.trace/info", 200),
    ("/api/fmc/schema/{table}/describe", "/api/fmc/schema/bronze.trace/describe?column=value", 200),
    ("/api/fmc/schema/{table}/describe", "/api/fmc/schema/bronze.trace/describe?column=record.sensor_name", 200),
    ("/api/fmc/schema/{table}/value_counts", "/api/fmc/schema/bronze.trace/value_counts?column=record.sensor_name", 200),
    ("/api/fmc/schema/{table}/value_counts", "/api/fmc/schema/bronze.trace/value_counts?column=nope", 400),
])
def test_응답이_계약_스키마를_지킨다(env, spec, path, url, code):
    c, _, _ = env
    r = c.get(url)
    assert r.status_code == code
    resp = spec["paths"][path]["get"]["responses"][str(code)]
    if "$ref" in resp:
        node = spec
        for part in resp["$ref"][2:].split("/"):
            node = node[part]
        resp = node
    errs = validate(r.json(), resp["content"]["application/json"]["schema"], spec)
    assert not errs, errs
