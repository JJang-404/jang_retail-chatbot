"""데이터 확인(SCR-05) 스키마 브라우저 — SQL을 치기 전에 표·열·값을 pandas처럼 본다(W1-P3-06 G).

| 메서드·경로 | operationId | pandas |
|---|---|---|
| GET /api/fmc/schema | getSchema | ``df.dtypes`` — 표 목록·설명·행 수·열(타입·null 허용·설명·예시)·jsonb 키 |
| GET /api/fmc/schema/{table}/head | getSchemaHead | ``df.sort_values(시각열, ascending=False).head(n)`` — 최신 n행, jsonb 키를 열로 펼침 |
| GET /api/fmc/schema/{table}/info | getSchemaInfo | ``df.info()`` — 열별 Non-Null·Null·dtype |
| GET /api/fmc/schema/{table}/describe | getSchemaDescribe | ``df.describe()`` / ``df[col].describe()`` — 숫자: count·mean·std·min·25%·50%·75%·max, 글자: count·unique·top·freq |
| GET /api/fmc/schema/{table}/value_counts | getSchemaValueCounts | ``df[col].value_counts().head(top)`` — jsonb 키(record.sensor_name)도 됨 |

안전(SQL 창과 같은 경계 — sql_exec.py E1~E6)
  S1 데이터 조회(head·info·describe·value_counts)는 서버가 만든 SQL을 ``ReadOnlySql.run``으로 실행한다 →
     SQL 검사기(SELECT 1문장·허용 스키마·LIMIT ≤ 1,000) + fmc_ro + 읽기 전용 트랜잭션 + 5초 + 늘 ROLLBACK.
     응답의 ``executed_sql``은 SQL 창에 그대로 붙여 넣어도 같은 결과가 나온다.
  S2 표 이름·열 이름·jsonb 키는 DB 목록(information_schema)에 있는 것만 받는다(그 밖은 404·400). run_id는 정규식으로 거른다.
     → SQL에 들어가는 식별자·문자열은 모두 목록 대조 + 정규식을 통과한 값뿐이다.
  S3 목록 조회(information_schema·pg_class·jsonb 키 표본)는 검사기가 막는 카탈로그를 읽어야 해서 ``_trusted``로 따로 부른다.
     고정 SQL + 매개변수 바인딩, 같은 fmc_ro 접속·읽기 전용·5초·ROLLBACK·current_user 확인. 사용자 입력 SQL은 여기로 오지 않는다.

설명·예시는 ``app/platform/data/postgres/schema_catalog.json``(NL2SQL 카탈로그, 계약 v0.2 요약)에서 가져오고,
없으면(이미지 안 등) DB 목록만으로 답한다(FMC_SCHEMA_CATALOG_FILE로 바꿀 수 있음).

MSSQL·Oracle 차이(mssql_oracle_note) 근거 — 공식 문서 확인(R-4, 2026-11-27):
  MSSQL TOP(n) https://learn.microsoft.com/en-us/sql/t-sql/queries/top-transact-sql ·
  JSON_VALUE(2016+) https://learn.microsoft.com/en-us/sql/t-sql/functions/json-value-transact-sql ·
  PERCENTILE_CONT는 OVER 필수(집계형 미지원) https://learn.microsoft.com/en-us/sql/t-sql/functions/percentile-cont-transact-sql ·
  Oracle FETCH FIRST n ROWS ONLY https://docs.oracle.com/en/database/oracle/oracle-database/19/sqlrf/SELECT.html ·
  Oracle PERCENTILE_CONT 집계형 가능 · STDDEV = 표본 표준편차 · JSON_VALUE(expr, '$.key') (같은 19c sqlrf).
  # 확인 필요: MSSQL STDEV가 표본(STDEVP와 구분)인지 — STDEV 문서에 '표본' 문구가 없음(learn.microsoft.com stdev-transact-sql)
  # 확인 필요: Oracle GROUP BY 열 번호 — 19c sqlrf GROUP BY 문법 그림을 텍스트로 못 읽음. 생성 SQL은 열 번호를 쓰지 않는다.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path as FsPath
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.concurrency import run_in_threadpool

from .service import NotFound
from .sql_exec import READONLY_ROLE, STATEMENT_TIMEOUT_MS, ReadOnlySql, SqlFailed, _jsonable

ALLOWED_SCHEMAS = ("bronze", "silver", "gold", "ops")
DEFAULT_RUN_ID = "live"
RUN_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$"
TABLE_PATTERN = r"^(bronze|silver|gold|ops)\.[a-z_][a-z0-9_]{0,62}$"
IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
KEY_SAMPLE_ROWS = 200  # jsonb 키를 찾는 최신 행 수
META_TTL_S = 60.0
# head 최근 창: 큰 표(추정 행 수 ≥ HEAD_WINDOW_MIN_ROWS)는 먼저 최근 HEAD_WINDOW_S초만 본다 → PG18 skip scan으로
# 인덱스 trace_eq_recv(equipment_id, received_ts)를 타서 전체 스캔(실측 1.4~4.3초, DB CPU 포화 시)을 피한다.
# 창 안 행이 n보다 적으면(끝난 실행 등) 창 없이 다시 실행. 실측: 2분 창 실행 9 ms, 10분 창 1.4초(비트맵 범위가 커짐) — 검증 문서 §4.
HEAD_WINDOW_S = 120
HEAD_WINDOW_MIN_ROWS = 50_000
DEFAULT_CATALOG = FsPath(__file__).resolve().parents[3] / "platform" / "data" / "postgres" / "schema_catalog.json"

NUMERIC_TYPES = {"smallint", "integer", "bigint", "numeric", "real", "double precision", "decimal"}
DATETIME_TYPES = {"timestamp with time zone", "timestamp without time zone", "date"}
PANDAS_DTYPE = {"smallint": "int16", "integer": "int32", "bigint": "int64", "numeric": "float64", "real": "float32",
                "double precision": "float64", "text": "object", "character varying": "object", "boolean": "bool",
                "timestamp with time zone": "datetime64[ns, UTC]", "timestamp without time zone": "datetime64[ns]",
                "date": "datetime64[ns]", "jsonb": "object(dict)", "json": "object(dict)", "uuid": "object"}
JSON_DTYPE = {"number": "float64", "string": "object", "boolean": "bool", "object": "object(dict)", "array": "object(list)"}

# ---------- 목록 조회(S3) — 고정 SQL, 매개변수만 바인딩 ----------
COLUMNS_SQL = """SELECT c.table_schema, c.table_name, t.table_type, c.column_name, c.data_type, c.is_nullable
FROM information_schema.columns c
JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name
WHERE c.table_schema = ANY(%s)
ORDER BY c.table_schema, c.table_name, c.ordinal_position"""
SCHEMATA_SQL = "SELECT schema_name FROM information_schema.schemata WHERE schema_name = ANY(%s) ORDER BY schema_name"
RELTUPLES_SQL = """SELECT n.nspname, c.relname, c.reltuples::bigint
FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p', 'v', 'm')"""
PK_SQL = """SELECT kcu.table_schema, kcu.table_name, kcu.column_name
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
  ON kcu.constraint_name = tc.constraint_name AND kcu.table_schema = tc.table_schema AND kcu.table_name = tc.table_name
WHERE tc.constraint_type = 'PRIMARY KEY' AND tc.table_schema = ANY(%s)
ORDER BY kcu.table_schema, kcu.table_name, kcu.ordinal_position"""
# jsonb 키 표본: 최신 KEY_SAMPLE_ROWS행의 키·타입·최신 예시. {tbl}·{col}·{ts}·{where}는 S2 목록 대조를 통과한 식별자만
KEYS_SQL = """SELECT k.key, array_agg(DISTINCT jsonb_typeof(k.value)) AS types, count(*) AS seen,
       (array_agg(k.value #>> '{{}}' ORDER BY r.ts DESC) FILTER (WHERE jsonb_typeof(k.value) <> 'null'))[1] AS example
FROM (SELECT {col} AS doc, {ts} AS ts FROM {tbl} {where} ORDER BY {ts} DESC LIMIT {n}) r, jsonb_each(r.doc) k
GROUP BY k.key ORDER BY k.key"""


@dataclass
class Col:
    name: str
    pg_type: str
    nullable: bool
    description: str = ""
    example: object = None

    @property
    def kind(self) -> str:
        if self.pg_type in NUMERIC_TYPES:
            return "numeric"
        if self.pg_type in DATETIME_TYPES:
            return "datetime"
        if self.pg_type in ("jsonb", "json"):
            return "json"
        return "text"

    @property
    def dtype(self) -> str:
        return PANDAS_DTYPE.get(self.pg_type, "object")


@dataclass
class Key:
    column: str
    key: str
    types: list[str]
    seen: int = 0
    example: object = None
    description: str = ""
    in_catalog: bool = False

    @property
    def jtype(self) -> str:
        real = [t for t in self.types if t != "null"]
        return real[0] if len(real) == 1 else ("mixed" if real else "null")

    @property
    def kind(self) -> str:
        return {"number": "numeric", "object": "json", "array": "json"}.get(self.jtype, "text")

    @property
    def label(self) -> str:
        return f"{self.column}.{self.key}"


@dataclass
class Table:
    schema: str
    name: str
    kind: str
    columns: list[Col] = field(default_factory=list)
    keys: dict[str, list[Key]] = field(default_factory=dict)
    description: str = ""
    primary_key: list[str] = field(default_factory=list)
    approx_rows: int | None = None

    @property
    def full(self) -> str:
        return f"{self.schema}.{self.name}"

    def col(self, name: str) -> Col | None:
        return next((c for c in self.columns if c.name == name), None)

    @property
    def has_run_id(self) -> bool:
        return self.col("run_id") is not None

    @property
    def time_col(self) -> str | None:
        names = [c.name for c in self.columns if c.kind == "datetime"]
        for pref in ("received_ts", "at_ts", "event_ts", "ingested_ts"):
            if pref in names:
                return pref
        return names[0] if names else None

    def flat_keys(self) -> list[Key]:
        """head·info에서 열로 펼칠 jsonb 키: 스칼라 값이고 표의 열 이름과 겹치지 않는 것(카탈로그 순서 먼저)."""
        out = []
        names = {c.name for c in self.columns}
        for keys in self.keys.values():
            for k in keys:
                if k.kind != "json" and k.key not in names and k.jtype != "null":
                    out.append(k)
        return out


# ---------- 카탈로그 파일(설명·예시) ----------
def load_catalog(path: str | os.PathLike | None = None) -> dict:
    p = FsPath(path or os.environ.get("FMC_SCHEMA_CATALOG_FILE") or DEFAULT_CATALOG)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {t["name"]: t for t in data.get("tables", []) if isinstance(t, dict) and "name" in t}


def _q(ident: str) -> str:
    """S2를 통과한 소문자 식별자만 오므로 따옴표 없이 쓴다(SQL 창에 붙여도 읽기 쉽게). 아니면 거절."""
    if not IDENT.match(ident):
        raise HTTPException(400, f"식별자 형식 오류: {ident!r}")
    return ident


def _lit(s: str) -> str:
    if "'" in s or "\\" in s:
        raise HTTPException(400, "문자열에 따옴표 불가")
    return f"'{s}'"


class SchemaBrowser:
    def __init__(self, ro: ReadOnlySql, catalog: dict | None = None, ttl_s: float = META_TTL_S,
                 trusted=None):
        self.ro = ro
        self.catalog = load_catalog() if catalog is None else catalog
        self.ttl_s = ttl_s
        self._trusted_fn = trusted  # 테스트: 목록 조회 가짜
        self._cache: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    # ----- S3 목록 조회 -----
    def _trusted(self, statements: list[tuple[str, tuple]]) -> list[list[tuple]]:
        if self._trusted_fn is not None:
            return self._trusted_fn(statements)
        conn = self.ro._open()
        try:
            with conn.transaction(force_rollback=True):
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
                who = conn.execute("SELECT current_user").fetchone()
                if not who or who[0] != READONLY_ROLE:
                    raise SqlFailed("SQL_ERROR", "세션 계정이 fmc_ro가 아님 — 실행하지 않음")
                return [conn.execute(sql, params).fetchall() for sql, params in statements]
        except SqlFailed:
            raise
        except Exception as exc:
            raise self.ro._translate(exc) from exc
        finally:
            conn.close()

    def meta(self, run_id: str) -> dict:
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(run_id)
            if hit and now - hit[0] < self.ttl_s:
                return hit[1]
        t0 = time.perf_counter()
        schemas = list(ALLOWED_SCHEMAS)
        cols, schemata, rel, pks = self._trusted([(COLUMNS_SQL, (schemas,)), (SCHEMATA_SQL, (schemas,)),
                                                  (RELTUPLES_SQL, (schemas,)), (PK_SQL, (schemas,))])
        tables: dict[str, Table] = {}
        for sch, name, ttype, cname, dtype, nullable in cols:
            if not (IDENT.match(sch) and IDENT.match(name) and IDENT.match(cname)):
                continue  # 이상한 이름은 브라우저에 싣지 않는다(S2)
            t = tables.setdefault(f"{sch}.{name}", Table(sch, name, "view" if "VIEW" in str(ttype) else "table"))
            t.columns.append(Col(cname, dtype, nullable == "YES"))
        for sch, name, n in rel:
            if f"{sch}.{name}" in tables:
                tables[f"{sch}.{name}"].approx_rows = max(int(n), 0) if n is not None and n >= 0 else None
        for sch, name, cname in pks:
            if f"{sch}.{name}" in tables:
                tables[f"{sch}.{name}"].primary_key.append(cname)
        # jsonb 키 표본(표마다 jsonb 열마다 1문장)
        stmts, order = [], []
        for t in tables.values():
            ts = t.time_col
            if not ts:
                continue
            where = f"WHERE run_id = {_lit(run_id)}" if t.has_run_id else ""
            for c in t.columns:
                if c.kind == "json":
                    stmts.append((KEYS_SQL.format(col=c.name, ts=ts, tbl=t.full, where=where, n=KEY_SAMPLE_ROWS), ()))
                    order.append((t, c.name))
        results = self._trusted(stmts) if stmts else []
        for (t, cname), rows in zip(order, results):
            t.keys[cname] = [Key(cname, k, sorted(set(types or [])), int(seen or 0), ex) for k, types, seen, ex in rows
                             if IDENT.match(str(k))]
        self._merge_catalog(tables)
        meta = {"tables": tables, "schemas": [r[0] for r in schemata],
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}
        with self._lock:
            self._cache[run_id] = (time.monotonic(), meta)
        return meta

    def _merge_catalog(self, tables: dict[str, Table]) -> None:
        for full, t in tables.items():
            cat = self.catalog.get(full) or {}
            t.description = cat.get("description", "")
            ccat = {c["name"]: c for c in cat.get("columns", []) if isinstance(c, dict)}
            for c in t.columns:
                if c.name in ccat:
                    c.description = ccat[c.name].get("description", "")
                    c.example = ccat[c.name].get("example")
            for jcol, klist in (cat.get("jsonb_keys") or {}).items():
                have = {k.key: k for k in t.keys.get(jcol, [])}
                ordered = []
                for kc in klist:
                    name = kc.get("key", "")
                    if not IDENT.match(name):
                        continue
                    k = have.pop(name, None) or Key(jcol, name, [str(kc.get("type", "string")).replace("integer", "number")
                                                                  .replace("text", "string")])
                    k.in_catalog = True
                    k.description = kc.get("note", "") or k.description
                    if k.example is None:
                        k.example = kc.get("example")
                    ordered.append(k)
                if jcol in t.keys or ordered:
                    t.keys[jcol] = ordered + sorted(have.values(), key=lambda k: k.key)

    def table(self, name: str, run_id: str) -> Table:
        t = self.meta(run_id)["tables"].get(name)
        if t is None:
            raise NotFound(f"표 없음 또는 fmc_ro가 읽을 수 없음: {name}")
        return t

    # ----- 열 지정 해석(S2) -----
    def resolve(self, t: Table, column: str) -> tuple[str, str, str, str, Key | Col]:
        """column → (SQL 식, 결과 열 이름, kind, pandas 열 이름, 원본). 'record.sensor_name' = jsonb 키."""
        c = t.col(column)
        if c is not None:
            if c.kind == "json":
                raise HTTPException(400, f"jsonb 열 {column}은 키를 지정: 예) {column}.{(t.keys.get(column) or [Key(column, 'key', [])])[0].key}")
            return _q(c.name), c.name, c.kind, c.name, c
        if "." in column:
            jcol, key = column.split(".", 1)
            k = next((k for k in t.keys.get(jcol, []) if k.key == key), None)
            if k is not None:
                expr = f"{_q(jcol)} ->> {_lit(_q(key))}"
                if k.kind == "numeric":
                    expr = f"({expr})::double precision"
                return expr, k.label, k.kind, k.label, k
        raise HTTPException(400, f"{t.full}에 없는 열: {column}")

    def _where(self, t: Table, run_id: str, extra: str = "") -> str:
        conds = [f"run_id = {_lit(run_id)}"] if t.has_run_id else []
        if extra:
            conds.append(extra)
        return f" WHERE {' AND '.join(conds)}" if conds else ""

    def _load_line(self, t: Table, run_id: str) -> str:
        w = f" WHERE run_id = '{run_id}'" if t.has_run_id else ""
        lines = [f'df = pd.read_sql("SELECT * FROM {t.full}{w}", conn)']
        for jcol in t.keys:
            lines.append(f'df = df.join(pd.json_normalize(df.pop("{jcol}")).add_prefix("{jcol}."))  # jsonb 펼치기')
        return "\n".join(lines)

    def _run(self, sql: str) -> dict:
        return self.ro.run(sql)

    # ----- 엔드포인트 -----
    def schema(self, run_id: str) -> dict:
        m = self.meta(run_id)
        out, counts_sql = [], []
        for t in m["tables"].values():
            if t.has_run_id:
                counts_sql.append(f"(SELECT count(*) FROM {t.full} WHERE run_id = {_lit(run_id)}) AS {t.schema}_{t.name}")
        run_rows: dict[str, int] = {}
        executed = None
        if counts_sql:
            executed_in = "SELECT " + ", ".join(counts_sql)
            r = self._run(executed_in)
            executed = r["executed_sql"]
            for name, v in zip(r["columns"], r["rows"][0] if r["rows"] else []):
                run_rows[name] = v
        for t in m["tables"].values():
            out.append({
                "name": t.full, "schema": t.schema, "table": t.name, "kind": t.kind, "description": t.description,
                "primary_key": t.primary_key, "approx_rows": t.approx_rows,
                "run_rows": run_rows.get(f"{t.schema}_{t.name}") if t.has_run_id else None,
                "time_column": t.time_col, "has_run_id": t.has_run_id,
                "columns": [{"name": c.name, "type": c.pg_type, "dtype": c.dtype, "kind": c.kind, "nullable": c.nullable,
                             "description": c.description, "example": _jsonable(c.example)} for c in t.columns],
                "jsonb_keys": {jcol: [{"key": k.key, "path": k.label, "type": k.jtype, "dtype": JSON_DTYPE.get(k.jtype, "object"),
                                       "kind": k.kind, "example": _jsonable(k.example), "description": k.description,
                                       "seen_in_recent": k.seen, "in_catalog": k.in_catalog,
                                       "sql": f"{jcol} ->> '{k.key}'"} for k in keys]
                               for jcol, keys in t.keys.items()},
            })
        empty = [s for s in m["schemas"] if not any(t.schema == s for t in m["tables"].values())]
        return {"run_id": run_id, "tables": out, "empty_schemas": empty, "allowed_schemas": list(ALLOWED_SCHEMAS),
                "limits": {"role": READONLY_ROLE, "max_rows": 1000, "timeout_s": STATEMENT_TIMEOUT_MS // 1000},
                "executed_sql": executed or "", "catalog_sql": COLUMNS_SQL,
                "pandas": "df.dtypes  # 표마다: pd.read_sql(\"SELECT * FROM bronze.trace WHERE run_id = 'live' LIMIT 0\", conn).dtypes",
                "mssql_oracle_note": "열 목록: MSSQL·Oracle 모두 INFORMATION_SCHEMA.COLUMNS(MSSQL) / ALL_TAB_COLUMNS(Oracle). "
                                     "행 수 추정: PG pg_class.reltuples ↔ MSSQL sys.dm_db_partition_stats ↔ Oracle ALL_TABLES.NUM_ROWS. "
                                     "SQL 창은 information_schema를 막아 두었다(허용 스키마 4개만) — 이 목록으로 대신 본다.",
                "meta_elapsed_ms": m["elapsed_ms"], "simulated": True}

    def head(self, name: str, n: int, run_id: str) -> dict:
        t = self.table(name, run_id)
        sel = [_q(c.name) for c in t.columns if c.kind != "json"]
        keys = t.flat_keys()
        sel += [f'{_q(k.column)} ->> {_lit(_q(k.key))} AS "{k.label}"' for k in keys]
        ts = t.time_col
        order = f" ORDER BY {_q(ts)} DESC" if ts else ""
        window = HEAD_WINDOW_S if ts and (t.approx_rows or 0) >= HEAD_WINDOW_MIN_ROWS else None
        r = None
        if window:
            recent = f"{_q(ts)} >= now() - INTERVAL '{window} seconds'"
            r = self._run(f"SELECT {', '.join(sel)} FROM {t.full}{self._where(t, run_id, recent)}{order} LIMIT {int(n)}")
            if r["row_count"] < n:
                r, window = None, None  # 최근 창에 n행이 없음 → 전체에서 다시
        if r is None:
            r = self._run(f"SELECT {', '.join(sel)} FROM {t.full}{self._where(t, run_id)}{order} LIMIT {int(n)}")
        op = f'df.sort_values("{ts}", ascending=False).head({n})' if ts else f"df.head({n})"
        if window:
            op = (f'recent = df[df["{ts}"] >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(seconds={window})]  # 최근 {window}초만(큰 표)\n'
                  f'recent.sort_values("{ts}", ascending=False).head({n})')
        note = (f"MSSQL: SELECT TOP ({n}) … ORDER BY {ts or '…'} DESC · Oracle: … ORDER BY {ts or '…'} DESC FETCH FIRST {n} ROWS ONLY"
                " (PG·MySQL은 LIMIT).")
        if keys:
            note += " jsonb 키 꺼내기 record ->> 'lot_id' → MSSQL JSON_VALUE(record, '$.lot_id') · Oracle JSON_VALUE(record, '$.lot_id')."
        if window:
            note += (f" 최근 {window}초 조건은 큰 표에서 인덱스(equipment_id, received_ts)를 타게 하려는 것 — "
                     f"MSSQL: {ts} >= DATEADD(second, -{window}, SYSDATETIMEOFFSET()) · Oracle: {ts} >= SYSTIMESTAMP - INTERVAL '{window}' SECOND.")
        return self._wrap(t, run_id, r, f"{self._load_line(t, run_id)}\n{op}", note,
                          flattened=[k.label for k in keys], n=n, window_s=window)

    def info(self, name: str, run_id: str) -> dict:
        t = self.table(name, run_id)
        items = [(c.name, _q(c.name), c.pg_type, c.dtype, "column") for c in t.columns]
        for k in t.flat_keys():
            items.append((k.label, f"{_q(k.column)} ->> {_lit(_q(k.key))}", f"jsonb {k.jtype}", JSON_DTYPE.get(k.jtype, "object"), "jsonb"))
        sel = ['count(*) AS "(전체 행)"'] + [f'count({expr}) AS "{label}"' for label, expr, *_ in items]
        sql = f"SELECT {', '.join(sel)} FROM {t.full}{self._where(t, run_id)}"
        r = self._run(sql)
        row = r["rows"][0] if r["rows"] else [0] * (len(items) + 1)
        total = int(row[0] or 0)
        cols = []
        for i, (label, _expr, pg_type, dtype, source) in enumerate(items):
            nn = int(row[i + 1] or 0)
            cols.append({"column": label, "source": source, "pg_type": pg_type, "dtype": dtype,
                         "non_null": nn, "null": total - nn})
        grid = {"columns": ["#", "열", "Non-Null Count", "Null", "Dtype", "PG 타입"],
                "rows": [[i, c["column"], c["non_null"], c["null"], c["dtype"], c["pg_type"]] for i, c in enumerate(cols)]}
        note = ("count(열)은 NULL을 빼고 센다 — MSSQL·Oracle 같음. jsonb 키는 MSSQL·Oracle에서 JSON_VALUE(record, '$.key')로 바꾼다. "
                "Null = 전체 행 − Non-Null(키가 없거나 JSON null).")
        out = self._wrap(t, run_id, r, f"{self._load_line(t, run_id)}\ndf.info()", note)
        out.update({"rows_total": total, "columns_info": cols, "result": grid})
        return out

    def describe(self, name: str, column: str | None, run_id: str) -> dict:
        t = self.table(name, run_id)
        if column:
            targets = [self.resolve(t, column)]
        else:
            targets = [self.resolve(t, c.name) for c in t.columns if c.kind == "numeric"]
            if not targets:
                raise HTTPException(400, f"{t.full}에 숫자 열 없음 — column= 으로 열을 지정")
        kinds = {k for _, _, k, _, _ in targets}
        if len(kinds) > 1:
            raise HTTPException(400, "숫자 열과 글자 열을 섞어 describe 할 수 없음")
        kind = kinds.pop()
        where = self._where(t, run_id)
        if kind == "numeric":
            stats = ["count", "mean", "std", "min", "25%", "50%", "75%", "max"]
            sel = []
            for expr, label, *_ in targets:
                sel += [f'count({expr}) AS "{label}|count"', f'avg({expr}) AS "{label}|mean"',
                        f'stddev_samp({expr}) AS "{label}|std"', f'min({expr}) AS "{label}|min"']
                sel += [f'percentile_cont({p}) WITHIN GROUP (ORDER BY {expr}) AS "{label}|{s}"'
                        for p, s in ((0.25, "25%"), (0.5, "50%"), (0.75, "75%"))]
                sel.append(f'max({expr}) AS "{label}|max"')
            sql = f"SELECT {', '.join(sel)} FROM {t.full}{where}"
            note = ("std = 표본 표준편차(pandas 기본 ddof=1과 같음). MSSQL: AVG(정수 열은 정수로 나옴 → CAST(x AS float)) · "
                    "STDEV · PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY x) OVER ()(MSSQL은 OVER 필수 — 집계형 없음, DISTINCT/TOP 1로 한 행). "
                    "Oracle: AVG · STDDEV(표본) · PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY x)(집계형 가능).")
        elif kind == "datetime":
            stats = ["count", "unique", "min", "max"]
            sel = []
            for expr, label, *_ in targets:
                sel += [f'count({expr}) AS "{label}|count"', f'count(DISTINCT {expr}) AS "{label}|unique"',
                        f'min({expr}) AS "{label}|min"', f'max({expr}) AS "{label}|max"']
            sql = f"SELECT {', '.join(sel)} FROM {t.full}{where}"
            note = "시각 열: min·max = 처음·마지막. MSSQL datetimeoffset · Oracle TIMESTAMP WITH TIME ZONE, 함수는 같다."
        else:
            if len(targets) != 1:
                raise HTTPException(400, "글자 열 describe는 column= 하나만")
            expr, label, *_ = targets[0]
            stats = ["count", "unique", "top", "freq"]
            sql = (f"WITH t AS (SELECT {expr} AS v FROM {t.full}{where}), "
                   f's AS (SELECT count(v) AS "count", count(DISTINCT v) AS "unique" FROM t), '
                   f'm AS (SELECT v AS "top", count(*) AS "freq" FROM t WHERE v IS NOT NULL GROUP BY v ORDER BY count(*) DESC, v LIMIT 1) '
                   f'SELECT s."count" AS "{label}|count", s."unique" AS "{label}|unique", m."top" AS "{label}|top", '
                   f'm."freq" AS "{label}|freq" FROM s LEFT JOIN m ON TRUE')
            note = ("글자 열: top = 가장 많은 값, freq = 그 횟수. MSSQL: m 부분을 SELECT TOP (1) v, COUNT(*) … ORDER BY COUNT(*) DESC, "
                    "LEFT JOIN … ON 1 = 1(ON TRUE 없음) · Oracle: FETCH FIRST 1 ROWS ONLY, ON 1 = 1.")
        if any(isinstance(src, Key) for *_, src in targets):
            note += " jsonb 키 → JSON_VALUE(record, '$.key'), 숫자 키는 CAST(… AS float)(MSSQL) / TO_NUMBER(…)(Oracle)."
        r = self._run(sql)
        row = dict(zip(r["columns"], r["rows"][0])) if r["rows"] else {}
        labels = [lbl for _, lbl, *_ in targets]
        grid = {"columns": [""] + labels, "rows": [[s] + [row.get(f"{lbl}|{s}") for lbl in labels] for s in stats]}
        if column is not None:
            op = f'df["{labels[0]}"].describe()'
        elif t.keys:  # json_normalize로 펼친 숫자 키까지 섞이지 않게 열을 적는다
            op = "df[[" + ", ".join(f'"{x}"' for x in labels) + "]].describe()  # 숫자 열(jsonb 키 제외)"
        else:
            op = "df.describe()"
        out = self._wrap(t, run_id, r, f"{self._load_line(t, run_id)}\n{op}", note, column=column, kind=kind)
        out.update({"stats": [{"column": lbl, **{s: row.get(f"{lbl}|{s}") for s in stats}} for lbl in labels],
                    "result": grid})
        return out

    def value_counts(self, name: str, column: str, top: int, run_id: str) -> dict:
        t = self.table(name, run_id)
        expr, label, kind, pcol, _src = self.resolve(t, column)
        if kind == "json":
            raise HTTPException(400, "jsonb 객체는 value_counts 불가 — 키를 지정")
        where = self._where(t, run_id, f"{expr} IS NOT NULL")
        sql = (f'SELECT {expr} AS "{label}", count(*) AS "count", '
               f'round(count(*) * 1.0 / sum(count(*)) OVER (), 4) AS "proportion" '
               f"FROM {t.full}{where} GROUP BY {expr} ORDER BY count(*) DESC, {expr} LIMIT {int(top)}")
        r = self._run(sql)
        note = (f"MSSQL: SELECT TOP ({top}) … ORDER BY COUNT(*) DESC · Oracle: … FETCH FIRST {top} ROWS ONLY. "
                "GROUP BY 에는 열 번호(GROUP BY 1) 대신 식을 그대로 쓴다(MSSQL 문법에 열 번호 없음). "
                "SUM(COUNT(*)) OVER () 비율 계산은 MSSQL·Oracle 같음(MSSQL 정수 나눗셈 주의 → * 1.0). NULL은 뺌 = pandas dropna=True.")
        if "->>" in expr:
            note += " jsonb 키 → JSON_VALUE(record, '$.key')."
        op = f'df["{pcol}"].value_counts().head({top})  # 비율: value_counts(normalize=True)'
        return self._wrap(t, run_id, r, f"{self._load_line(t, run_id)}\n{op}", note, column=column, top=top)

    def _wrap(self, t: Table, run_id: str, r: dict, pandas: str, note: str, **extra) -> dict:
        return {"table": t.full, "run_id": run_id if t.has_run_id else None,
                "result": {"columns": r["columns"], "rows": r["rows"]}, "row_count": r["row_count"],
                "truncated": r["truncated"], "elapsed_ms": r["elapsed_ms"], "executed_sql": r["executed_sql"],
                "pandas": pandas, "mssql_oracle_note": note, "simulated": True, **extra}


# ---------- 라우터 ----------
TablePath = Annotated[str, Path(pattern=TABLE_PATTERN, description="스키마.표 예) bronze.trace")]
SchemaRunId = Annotated[str, Query(pattern=RUN_ID_PATTERN, description="적재 실행 ID. 기본 live(run_id 열이 없는 표는 무시)")]
ColumnQuery = Annotated[str, Query(min_length=1, max_length=130, pattern=r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)?$",
                                   description="열 이름 또는 jsonb 키(record.sensor_name)")]


def schema_router(browser: SchemaBrowser) -> APIRouter:
    r = APIRouter(tags=["data"])

    @r.get("/api/fmc/schema", operation_id="getSchema",
           summary="데이터 확인 — 표·열(타입·null·설명·예시)·jsonb 키·행 수(df.dtypes). fmc_ro로 읽을 수 있는 것만")
    async def get_schema(run_id: SchemaRunId = DEFAULT_RUN_ID):
        return await run_in_threadpool(browser.schema, run_id)

    @r.get("/api/fmc/schema/{table}/head", operation_id="getSchemaHead",
           summary="최신 n행(df.head) — jsonb record를 키 열로 펼침, 실행한 SQL·pandas 같은 코드 포함")
    async def get_head(table: TablePath, n: Annotated[int, Query(ge=1, le=100)] = 10, run_id: SchemaRunId = DEFAULT_RUN_ID):
        return await run_in_threadpool(browser.head, table, n, run_id)

    @r.get("/api/fmc/schema/{table}/info", operation_id="getSchemaInfo",
           summary="열별 Non-Null·Null·dtype(df.info)")
    async def get_info(table: TablePath, run_id: SchemaRunId = DEFAULT_RUN_ID):
        return await run_in_threadpool(browser.info, table, run_id)

    @r.get("/api/fmc/schema/{table}/describe", operation_id="getSchemaDescribe",
           summary="요약 통계(df.describe) — 숫자: count·mean·std·min·25/50/75%·max, 글자: count·unique·top·freq")
    async def get_describe(table: TablePath, column: Annotated[str | None, Query(min_length=1, max_length=130,
                           pattern=r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)?$")] = None,
                           run_id: SchemaRunId = DEFAULT_RUN_ID):
        return await run_in_threadpool(browser.describe, table, column, run_id)

    @r.get("/api/fmc/schema/{table}/value_counts", operation_id="getSchemaValueCounts",
           summary="값별 건수(df[col].value_counts) — jsonb 키(record.sensor_name)도 됨")
    async def get_value_counts(table: TablePath, column: ColumnQuery, top: Annotated[int, Query(ge=1, le=100)] = 20,
                               run_id: SchemaRunId = DEFAULT_RUN_ID):
        return await run_in_threadpool(browser.value_counts, table, column, top, run_id)

    return r
