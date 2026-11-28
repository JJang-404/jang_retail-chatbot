"""FastAPI 앱 — 계약 ``P3_설계/api/fmc-data.yaml``(0.3.0). 판정은 코드(LLM 없음 — ADR-203).

| 메서드·경로 | operationId | 설명 |
|---|---|---|
| GET /api/fmc/line/summary | getLineSummary | 라인 현황(8대 상태 수·최대 수신 지연·오늘 알람·KPI) — W1-P3-06 |
| GET /api/fmc/equipment | listEquipmentStatus | 설비별 상태(normal·delayed·down·anomaly)·마지막 수신 경과·Lot·Wafer + 기존 진단 |
| GET /api/fmc/equipment/{equipmentId}/snapshot | getEquipmentSnapshot | 장비 1대 지금 상태 + 센서별 최근 값·기대값·상태(판정 루프 스냅숏) — W1-P3-06 K |
| GET /api/fmc/equipment/{equipmentId}/sensors | listSensors | 센서 목록(이름·단위·샘플링 Hz·FDC 항목) — W1-P3-06 |
| GET /api/fmc/equipment/{equipmentId}/trend | getTrend | 웨이퍼 요약값 추세 + 기준선 ±3σ(FMC-F008-AC4) — W1-P3-06 |
| GET /api/fmc/equipment/{equipmentId}/wafers/{waferId}/trace | getWaferTrace | 웨이퍼 안 trace, 전처리/원본(FMC-F010-AC4) — W1-P3-06 |
| GET /api/fmc/tttm | getTttm | 장비 간 비교(TTTM) — W1-P3-06 |
| GET·PUT /api/fmc/preprocess/config | getPreprocessConfig·putPreprocessConfig | 전처리 설정(FMC-F010-AC3) — W1-P3-06 |
| POST /api/fmc/sql | runSql | SQL 창(fmc_ro, SELECT 1문장·1,000행·5초, FMC-F010-AC1) — W1-P3-06 |
| GET /api/fmc/sql/examples | listSqlExamples | 회색 예시(app/data/seed/sql_examples.json) — W1-P3-06 |
| GET /api/fmc/schema · /schema/{table}/head·info·describe·value_counts | getSchema·getSchemaHead·… | 스키마 브라우저(pandas식, fmc_ro) — W1-P3-06 G, schema_browser.py |
| GET /api/fmc/equipment/{equipmentId}/path | getPathStatus | 구간별 상태·마지막 수신·원인 구간(FMC-F001, 과제의 ``/paths/{id}/status``) |
| GET /api/fmc/equipment/{equipmentId}/judgement | getJudgement | 값 판정(5σ·4σ·EWMA·코사인 분류, FMC-F002) |
| GET /api/fmc/alerts | listAlerts | 상태 전이 알람(ops.alert, 시각 내림차순) + 값 이상 알람 7항목(kind=value) |
| GET /healthz | fmcDataHealth | 준비 상태(PostgreSQL 연결) — readiness. liveness는 TCP 프로브(계약에 경로 없음) |

실행: ``uv run uvicorn fmc_data.main:app --host 0.0.0.0 --port 8082 --no-access-log``
로그: 한 줄에 JSON 하나(stdout). ``X-Request-Id``를 받아(없으면 생성) 모든 로그와 응답 헤더에 싣는다.
형식 오류는 FastAPI 기본 422 대신 400 ``BAD_REQUEST``(계약 Error 형식) — 명세에서도 422를 지운다.
출처(J-6 복사 후 수정): 리테일 retrieval-service main.py의 요청 ID 미들웨어·오류 처리기·``_openapi_without_422`` 방식.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path as FsPath
from typing import Annotated, Literal

from fastapi import Body, FastAPI, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .config import Settings, load_settings
from .judge_loop import JudgeLoop
from .logjson import request_id_var, setup_logging
from .monitor import Monitor, PreprocessStore
from .preprocess import ConfigError
from .repo import PgRepo, Repo, UpstreamError
from .service import Clock, FmcData, NotFound
from .schema_browser import SchemaBrowser, schema_router
from .sql_exec import ReadOnlySql, SqlFailed, SqlRejected, ro_conninfo

API_VERSION = "0.3.0"  # 계약 info.version (W1-P3-06에서 0.1.0 → 0.2.0, Q 동시 다발 이상에서 0.3.0 — 기존 경로·필드는 그대로)
ID_PATTERN = r"^[A-Z0-9][A-Z0-9_-]*$"  # 계약 IdToken
log = logging.getLogger("fmc_data.api")

EquipmentIdPath = Annotated[str, Path(alias="equipmentId", pattern=ID_PATTERN, description="설비 ID 예) EQP-03")]
WaferIdPath = Annotated[str, Path(alias="waferId", pattern=ID_PATTERN, description="웨이퍼 ID 예) LOT-03-0001-W05")]
RunIdQuery = Annotated[str | None, Query(description="적재 실행 ID(bronze.*.run_id). 없으면 가장 최근 실행")]
SvidQuery = Annotated[int, Query(ge=0, le=2_147_483_647, description="센서 SVID 예) 1004")]
ModeQuery = Annotated[Literal["pre", "raw"], Query(description="pre = 전처리 결과, raw = 원본(제외·보정 표시)")]
StatQuery = Annotated[Literal["mean", "max", "min", "slope"] | None,
                      Query(description="웨이퍼 요약값. 없으면 전처리 설정 summary의 첫 항목")]


class SqlBody(BaseModel):
    sql: str = Field(min_length=1, max_length=20000, description="SELECT 1문장")


def _err(status: int, code: str, message: str, **extra) -> JSONResponse:
    rid = request_id_var.get()
    return JSONResponse(status_code=status, content={"code": code, "message": message, "request_id": rid, **extra},
                        headers={"X-Request-Id": rid})


def load_examples(path: str) -> list[dict]:
    """회색 예시 원천(§5). 파일이 없거나 형식이 틀리면 빈 목록(다른 작업이 만드는 중일 수 있음)."""
    if not path:
        return []
    p = FsPath(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("sql_examples.json을 못 읽음", extra={"error": str(e)})
        return []
    if isinstance(data, dict):
        data = data.get("items") or data.get("examples") or []
    if not isinstance(data, list):
        return []
    keys = ("id", "kind", "title", "text", "purpose", "practice_note")
    out = []
    for i, d in enumerate(data):
        if not isinstance(d, dict) or not isinstance(d.get("text"), str):
            continue
        item = {k: d.get(k) for k in keys}
        item["id"] = str(item["id"] or f"ex-{i + 1:02d}")
        item["kind"] = item["kind"] if item["kind"] in ("sql", "question") else "sql"
        out.append({**{k: v for k, v in d.items() if k not in keys}, **item})
    return out


def create_app(settings: Settings | None = None, repo: Repo | None = None, clock: Clock | None = None,
               sql_runner: ReadOnlySql | None = None, store: PreprocessStore | None = None,
               schema_browser: SchemaBrowser | None = None) -> FastAPI:
    s = settings or load_settings()
    setup_logging(s.log_level)
    svc = FmcData(repo or PgRepo(s.pg_dsn, s.pg_connect_timeout_s, s.pg_pool_max, s.pg_statement_timeout_ms), s, clock)
    loop = JudgeLoop(svc, s.loop_run_id) if s.judge_loop else None
    mon = Monitor(svc, store or PreprocessStore(s.preprocess_file), loop)
    sql = sql_runner or ReadOnlySql(ro_conninfo(s.pg_dsn, s.ro_dsn), s.ro_password)

    @asynccontextmanager
    async def lifespan(_app):
        if loop is not None:
            loop.start()
        try:
            yield
        finally:
            if loop is not None:
                loop.stop()

    app = FastAPI(title="fmc-data API", version=API_VERSION, lifespan=lifespan,
                  summary="수집 경로 상태·값 판정·알람 조회 (코드 판정, LLM 없음)",
                  description="계약 정본: `P3_설계/api/fmc-data.yaml`. 모든 응답은 가상 데이터(`simulated: true`).",
                  openapi_tags=[{"name": "path", "description": "수집 경로 상태(F001)"},
                                {"name": "judgement", "description": "값 이상 판정(F002)"},
                                {"name": "alert", "description": "상태 전이 알람"},
                                {"name": "monitor", "description": "모니터링 재설계(W1-P3-06)"},
                                {"name": "data", "description": "데이터 확인 — SQL 창·전처리(F010)"},
                                {"name": "ops", "description": "상태 확인"}])
    app.state.svc, app.state.monitor, app.state.loop, app.state.sql = svc, mon, loop, sql
    app.state.schema = schema_browser or SchemaBrowser(sql)  # W1-P3-06 G 스키마 브라우저(같은 fmc_ro 실행기)
    log.info("시작", extra={"settings": s.public_dict(), "version": __version__})

    @app.middleware("http")
    async def request_id_mw(request: Request, call_next):
        rid = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        token = request_id_var.set(rid)
        t0 = time.perf_counter()
        status = 500
        try:
            resp = await call_next(request)
            status = resp.status_code
            resp.headers["X-Request-Id"] = rid
            return resp
        finally:
            log.info("요청", extra={"method": request.method, "path": request.url.path, "status": status,
                                     "duration_ms": round((time.perf_counter() - t0) * 1000, 1)})
            request_id_var.reset(token)

    @app.exception_handler(RequestValidationError)
    async def _bad(_, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", []))
        return _err(400, "BAD_REQUEST", f"요청 형식 오류: {where} {first.get('msg', '')}".strip())

    @app.exception_handler(NotFound)
    async def _nf(_, e: NotFound):
        return _err(404, "NOT_FOUND", str(e))

    @app.exception_handler(ConfigError)
    async def _cfg(_, e: ConfigError):
        return _err(400, "BAD_REQUEST", f"전처리 설정 오류: {e}")

    @app.exception_handler(SqlRejected)
    async def _sql_rej(_, e: SqlRejected):
        return _err(400, "SQL_REJECTED", f"실행하지 않음: {e.reason}", reason=e.reason, check=e.check)

    @app.exception_handler(SqlFailed)
    async def _sql_fail(_, e: SqlFailed):
        return _err(400, e.code, f"실행 실패: {e.reason}", reason=e.reason)

    @app.exception_handler(UpstreamError)
    async def _up(_, e: UpstreamError):
        log.warning("DB 사용 불가", extra={"error": str(e)})
        return _err(503, "UPSTREAM_ERROR", "데이터베이스를 사용할 수 없습니다")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_, e: StarletteHTTPException):
        code = {400: "BAD_REQUEST", 404: "NOT_FOUND"}.get(e.status_code, "INTERNAL")
        return _err(e.status_code, code, str(e.detail))

    @app.exception_handler(Exception)
    async def _internal(_, e: Exception):
        log.exception("내부 오류")
        return _err(500, "INTERNAL", "내부 오류")

    @app.get("/api/fmc/line/summary", tags=["monitor"], operation_id="getLineSummary",
             summary="라인 현황 — 장비 수·상태별 수·최대 수신 지연·오늘 알람·KPI(SCR-01 상단)")
    async def line_summary(run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.line_summary, run_id)

    @app.get("/api/fmc/equipment", tags=["path"], operation_id="listEquipmentStatus",
             summary="설비별 상태·마지막 수신 경과·Lot·Wafer와 경로 진단 요약(화면 15초 주기 조회, FMC-F008-AC3)")
    async def list_equipment(run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.list_equipment, run_id)

    @app.get("/api/fmc/equipment/{equipmentId}/snapshot", tags=["monitor"], operation_id="getEquipmentSnapshot",
             summary="장비 1대 지금 상태 + 센서별 최근 값·기대값·상태(normal·anomaly·missing) — 판정 루프 스냅숏(W1-P3-06 K)")
    async def equipment_snapshot(equipment_id: EquipmentIdPath, run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.equipment_snapshot, equipment_id, run_id)

    @app.get("/api/fmc/equipment/{equipmentId}/sensors", tags=["monitor"], operation_id="listSensors",
             summary="설비 센서 목록(이름·단위·샘플링 Hz·FDC 항목)")
    async def sensors(equipment_id: EquipmentIdPath, run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.sensors, equipment_id, run_id)

    @app.get("/api/fmc/equipment/{equipmentId}/trend", tags=["monitor"], operation_id="getTrend",
             summary="센서 웨이퍼 요약값 추세 + 기준선 평균·±3σ(FMC-F008-AC4, 전처리 설정 반영)")
    async def trend(equipment_id: EquipmentIdPath, svid: SvidQuery,
                    wafers: Annotated[int, Query(ge=1, le=500)] = 50, mode: ModeQuery = "pre",
                    stat: StatQuery = None, run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.trend, equipment_id, svid, wafers, mode, stat, run_id)

    @app.get("/api/fmc/equipment/{equipmentId}/wafers/{waferId}/trace", tags=["monitor"], operation_id="getWaferTrace",
             summary="웨이퍼 한 장 trace — 전처리/원본, 점마다 kept·excluded·filled와 사유(FMC-F010-AC4)")
    async def wafer_trace(equipment_id: EquipmentIdPath, wafer_id: WaferIdPath, svid: SvidQuery,
                          mode: ModeQuery = "pre", run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.trace, equipment_id, wafer_id, svid, mode, run_id)

    @app.get("/api/fmc/tttm", tags=["monitor"], operation_id="getTttm",
             summary="설비 비교(TTTM) — 장비별 최근 웨이퍼 요약값 평균과 전체 평균 대비 σ 배수")
    async def tttm(svid: SvidQuery, stat: StatQuery = None, run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.tttm, svid, stat, run_id)

    @app.get("/api/fmc/preprocess/config", tags=["data"], operation_id="getPreprocessConfig",
             summary="전처리 설정(Step·안정화 구간, 이상치·결측, 샘플링 맞춤, 웨이퍼 요약값)")
    async def get_preprocess():
        return mon.store.as_dict()

    @app.put("/api/fmc/preprocess/config", tags=["data"], operation_id="putPreprocessConfig",
             summary="전처리 설정 바꾸기 — 다음 조회부터 같은 원본으로 다시 계산(FMC-F010-AC3, 5초 이내)")
    async def put_preprocess(body: Annotated[dict, Body(description="PreprocessConfig. 빠진 항목은 기본값")]):
        mon.store.put(body)
        return mon.store.as_dict()

    @app.post("/api/fmc/sql", tags=["data"], operation_id="runSql",
              summary="SQL 창 — fmc_ro로 SELECT 1문장(1,000행·5초). 그 밖은 DB 호출 0회로 400 SQL_REJECTED")
    async def run_sql(body: SqlBody):
        return await run_in_threadpool(sql.run, body.sql)

    @app.get("/api/fmc/sql/examples", tags=["data"], operation_id="listSqlExamples",
             summary="회색 예시(자연어 질문·실무 FDC SQL) — app/data/seed/sql_examples.json")
    async def sql_examples(kind: Annotated[Literal["sql", "question"] | None, Query()] = None):
        items = load_examples(s.sql_examples_file)
        if kind:
            items = [i for i in items if i["kind"] == kind]
        return {"items": items}

    app.include_router(schema_router(app.state.schema))  # GET /api/fmc/schema/** (W1-P3-06 G)

    @app.get("/api/fmc/equipment/{equipmentId}/path", tags=["path"], operation_id="getPathStatus",
             summary="설비 한 대의 구간별 상태와 원인 구간 진단(FSD-01 get_path_status)")
    async def get_path(equipment_id: EquipmentIdPath, run_id: RunIdQuery = None):
        return await run_in_threadpool(svc.path_status, equipment_id, run_id)

    @app.get("/api/fmc/equipment/{equipmentId}/judgement", tags=["judgement"], operation_id="getJudgement",
             summary="[제안 경로] 설비 한 대의 최근 값 판정 결과(배너 7항목, FMC-F008-AC2)")
    async def get_judgement(equipment_id: EquipmentIdPath, run_id: RunIdQuery = None):
        return await run_in_threadpool(mon.judgement, equipment_id, run_id)  # 0.3.0: 루프 켜짐이면 장비 행과 같은 계통 결과

    @app.get("/api/fmc/alerts", tags=["alert"], operation_id="listAlerts",
             summary="상태 전이 알람 목록(시각 내림차순, FSD-01 list_alerts)")
    async def list_alerts(
        equipment_id: Annotated[str | None, Query(pattern=ID_PATTERN)] = None,
        since: Annotated[datetime | None, Query()] = None,
        until: Annotated[datetime | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        run_id: RunIdQuery = None,
    ):
        return await run_in_threadpool(svc.alerts, equipment_id, since, until, limit, run_id)

    @app.get("/api/fmc/logs", tags=["data"], operation_id="listLogs",
             summary="수집 로그 — 최근 기록을 시간 역순 한 줄씩(0.3.0, W1-P3-06 T)")
    async def list_logs(
        limit: Annotated[int, Query(ge=1, le=300)] = 200,
        equipment_id: Annotated[str | None, Query(pattern=ID_PATTERN)] = None,
        source: Annotated[Literal["trace", "heartbeat", "alert"] | None, Query()] = None,
        level: Annotated[Literal["info", "warn", "alarm"] | None, Query()] = None,
        q: Annotated[str | None, Query(max_length=100)] = None,
        run_id: RunIdQuery = None,
    ):
        return await run_in_threadpool(svc.logs, equipment_id, source, level, q, limit, run_id)

    @app.get("/healthz", tags=["ops"], operation_id="fmcDataHealth",
             summary="준비 상태(PostgreSQL 연결). FMC-F009-AC2 verify_dev 대상")
    async def healthz():
        try:
            await run_in_threadpool(svc.repo.ping)
            return {"status": "ok", "checks": {"postgres": "ok"}}
        except UpstreamError:
            return JSONResponse(status_code=503, content={"status": "down", "checks": {"postgres": "unreachable"}})

    _openapi = app.openapi

    def openapi_without_422():
        if app.openapi_schema:
            return app.openapi_schema
        spec = _openapi()
        for item in spec.get("paths", {}).values():
            for op in item.values():
                if isinstance(op, dict) and "422" in op.get("responses", {}):
                    del op["responses"]["422"]
                    op["responses"]["400"] = {"description": "요청 형식 오류(code=BAD_REQUEST)"}
        app.openapi_schema = spec
        return spec

    app.openapi = openapi_without_422
    return app


def _lazy_app() -> FastAPI:
    return create_app()


class _LazyApp:
    """``uvicorn fmc_data.main:app`` — import 시점이 아니라 첫 요청 때 설정을 읽는다(테스트 import가 DB를 건드리지 않게)."""

    def __init__(self):
        self._app = None

    async def __call__(self, scope, receive, send):
        if self._app is None:
            self._app = _lazy_app()
        await self._app(scope, receive, send)


app = _LazyApp()
