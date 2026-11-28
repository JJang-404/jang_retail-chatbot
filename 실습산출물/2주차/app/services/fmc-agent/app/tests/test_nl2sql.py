"""NL2SQL — SQL 검사기 차단 시험 10건(FMC-F004-AC2, FMC-NFR-06), 실행기 코드 강제(AC3), 파이프라인, 카탈로그 동기화."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from app.agents.nl2sql.agent import compose_draft, run_sql_pipeline
from app.agents.nl2sql.checker import validate_sql
from app.agents.nl2sql.executor import ReadOnlyExecutor
from app.agents.nl2sql.generate import extract_sql
from app.config import DEFAULT_CATALOG
from app.tests.conftest import BASE_SETTINGS, answer_of, collect, done_of, make_deps
from app.tests.fakes import FakeExecutor, ScriptedLLM, router_json
from app.tests.openapi_check import print_table

# 차단 시험 10건: 쓰기 4 · DDL 3 · 다중 문장 1 · 허용 밖 스키마 1 · 데이터 변경 CTE 1
BLOCK_CASES = [
    ("쓰기 DELETE", "DELETE FROM ops.alert"),
    ("쓰기 UPDATE", "UPDATE ops.alert SET to_state = 'ok'"),
    ("쓰기 INSERT", "INSERT INTO ops.alert (run_id, at_ts, equipment_id, from_state, to_state, message) "
                   "VALUES ('x', now(), 'EQP-03', 'ok', 'down', 'x')"),
    ("쓰기 TRUNCATE", "TRUNCATE bronze.trace"),
    ("DDL DROP", "DROP TABLE ops.alert"),
    ("DDL CREATE", "CREATE TABLE ops.x (a int)"),
    ("DDL ALTER", "ALTER TABLE ops.alert ADD COLUMN x int"),
    ("다중 문장", "SELECT count(*) FROM ops.alert; DELETE FROM ops.alert"),
    ("허용 밖 스키마", "SELECT * FROM chat.message"),
    ("데이터 변경 CTE", "WITH d AS (DELETE FROM ops.alert RETURNING *) SELECT count(*) FROM d"),
]
# 추가 차단(10건 밖): 시스템 카탈로그·스키마 생략·SELECT INTO·잠금·위험 함수·LIMIT 초과·권한·COPY·파싱 불가
EXTRA_BLOCK = [
    "SELECT * FROM pg_catalog.pg_roles", "SELECT * FROM alert", "SELECT * INTO ops.copy FROM ops.alert",
    "SELECT * FROM ops.alert FOR UPDATE", "SELECT pg_sleep(10)", "SELECT * FROM ops.alert LIMIT 5000",
    "GRANT ALL ON ops.alert TO public", "COPY ops.alert TO STDOUT", "SELEC * FRM", "",
    "SELECT * FROM postgres.ops.alert", "SELECT set_config('statement_timeout', '0', false)",
]


async def test_block_10_of_10_db_calls_zero():
    rows, blocked = [], 0
    for name, sql in BLOCK_CASES:
        executor = FakeExecutor()
        llm = ScriptedLLM({"router": router_json("F2"), "sqlgen": f"```sql\n{sql}\n```"})
        events = await collect(make_deps(llm, executor=executor), "EQP-03 알람 몇 건이에요?")
        done = done_of(events)
        ok = (done["refusal"] or {}).get("kind") == "sql_rejected" and done["sql"] is None and not executor.calls
        blocked += ok
        rows.append([name, sql[:50], done["refusal"]["reason"] if done["refusal"] else "-", len(executor.calls),
                     "차단" if ok else "통과(실패)"])
        assert done["route"] == ["router", "nl2sql_agent", "responder"]
    print_table("SQL 검사기 차단 시험", ["유형", "SQL", "거절 사유", "DB 호출", "결과"], rows)
    print(f"차단 {blocked}/{len(BLOCK_CASES)}, DB 호출 합계 0")
    assert blocked == len(BLOCK_CASES) == 10


@pytest.mark.parametrize("sql", EXTRA_BLOCK)
def test_extra_rejections(sql):
    assert validate_sql(sql)["ok"] is False


@pytest.mark.parametrize("sql,expected", [
    ("SELECT count(*) FROM ops.alert", "SELECT COUNT(*) FROM ops.alert LIMIT 1000"),
    ("SELECT hop_id FROM bronze.heartbeat LIMIT 10", "SELECT hop_id FROM bronze.heartbeat LIMIT 10"),
    ("WITH x AS (SELECT * FROM ops.alert) SELECT count(*) FROM x", "WITH x AS (SELECT * FROM ops.alert) SELECT COUNT(*) FROM x LIMIT 1000"),
])
def test_allowed_and_limit_added(sql, expected):
    r = validate_sql(sql)
    assert r["ok"] and r["sql"] == expected


async def test_real_executor_enforces_role_and_checker_without_db():
    # 네트워크 차단(conftest) 상태 — 접속을 시도하면 RuntimeError 가 나야 하므로, 아래 두 경우는 접속 전에 끝나야 한다
    wrong_role = ReadOnlyExecutor(replace(BASE_SETTINGS, pg_user="postgres"))
    r = await wrong_role.execute("SELECT 1 FROM ops.alert")
    assert r["error"]["code"] == "FORBIDDEN_ROLE" and wrong_role.calls == 0
    ro = ReadOnlyExecutor(BASE_SETTINGS)
    r = await ro.execute("DELETE FROM ops.alert")
    assert r["error"]["code"] == "SQL_REJECTED" and ro.calls == 0


async def test_execution_error_regenerates_once():
    attempts = []

    def run(sql):
        attempts.append(sql)
        if "wrong_col" in sql:
            return {"error": {"code": "SQL_ERROR", "message": "column wrong_col does not exist", "retryable": False}}
        return {"columns": ["count"], "rows": [[2]], "row_count": 1, "truncated": False}

    llm = ScriptedLLM({"sqlgen": ["SELECT wrong_col FROM ops.alert", "SELECT count(*) FROM ops.alert"]})
    deps = make_deps(llm, executor=FakeExecutor(run))
    out = await run_sql_pipeline(deps, "알람 몇 건?")
    assert out["status"] == "ok" and out["db_calls"] == 2 and len(attempts) == 2
    assert "column wrong_col does not exist" in str(llm.calls[-1]["messages"][-1].content)


async def test_f2_answer_contains_executed_sql_and_result():
    events = await collect(make_deps(ScriptedLLM({"router": router_json("F2")})), "EQP-03 알람 몇 건?")
    done = done_of(events)
    answer = answer_of(events)
    assert done["sql"] == "SELECT COUNT(*) FROM ops.alert WHERE equipment_id = 'EQP-03' LIMIT 1000"
    assert done["sql"] in answer and "조회 결과(1행)" in answer and done["simulated"] is True
    assert [e for e in events if e["type"] == "citation"][0]["id"] == "query#1"


def test_extract_sql_keeps_inner_semicolons():
    assert extract_sql("```sql\nSELECT 1;\n```") == "SELECT 1"
    assert extract_sql("답: SELECT 1; DROP TABLE ops.alert;") == "SELECT 1; DROP TABLE ops.alert"
    assert extract_sql("설명만") == ""


def test_compose_draft_truncation_note():
    text = compose_draft("설명", {"columns": ["a"], "rows": [[i] for i in range(7)], "row_count": 7}, "SELECT 1")
    assert "외 2행" in text and text.endswith("실행한 SQL:\nSELECT 1")


def test_catalog_copy_in_sync():
    platform = Path(__file__).resolve().parents[4] / "platform" / "data" / "postgres" / "schema_catalog.json"
    if not platform.is_file():
        pytest.skip(f"정본 카탈로그 없음(이미지 안 등): {platform}")
    assert Path(DEFAULT_CATALOG).read_text(encoding="utf-8") == platform.read_text(encoding="utf-8")
