"""FastAPI — `POST /v1/agent/stream`(SSE, 별칭 `/agent/stream`), `GET /healthz` (계약: P3_설계/api/agent.yaml). 포트 8000.

출처: 리테일 agent-orchestrator app/api.py 복사 후 FMC 계약으로 교체(J-6): mode=operator, 노드·출처 종류 교체,
done 에 refusal·sql·clarify·simulated 추가, 도구 오류(ToolFailure) → error(UPSTREAM_ERROR|UPSTREAM_TIMEOUT).

Swagger(OpenAPI) 명세 (W1-P4-02 보완)
- FastAPI 기본 경로: Swagger UI `/docs`, 명세 `/openapi.json`, ReDoc `/redoc`. 클러스터 내부 전용이라
  `kubectl port-forward` 로 연다.
- 명세의 경로·메서드·operationId·info.version 은 계약 정본 `P3_설계/api/agent.yaml` 과 같게 맞춘다
  (`app/tests/test_swagger.py` 가 대조).
- SSE 응답(200)은 `text/event-stream` 으로 표시하고, 스키마는 이벤트 data 의 판별 유니온 `StreamEvent`
  (agent·token·citation·done·error, 판별 필드 `type`)다. FastAPI 는 추가 응답 모델을 route 의 기본 media type
  (application/json)에 넣으므로 `_patch_openapi` 가 200 응답만 `text/event-stream` 으로 옮긴다.
- 형식 오류는 FastAPI 기본 422 대신 400(`BAD_REQUEST`)으로 응답하므로 명세에서도 자동 422 를 지운다.
- 이벤트·오류·상태 모델(`StreamEvent`·`Error`·`Health`)은 **문서화 전용**이다. 실제 이벤트가 이 스키마를
  지키는지는 `app/tests/test_swagger.py` 의 명세 기반 API 테스트가 검사한다.

SSE 변환 (설계서 §6)
- 그래프는 `graph.astream(input, config, stream_mode=["updates", "messages", "custom"])` 로 실행.
  여러 모드를 주면 (mode, chunk) 튜플이 나온다 — https://docs.langchain.com/oss/python/langgraph/streaming
- custom: 노드가 get_stream_writer 로 쓴 agent(start)·citation·token → 그대로 SSE.
- updates: 노드 완료 → agent(end, detail) + done.route 순서 기록.
- messages: 워커 LLM 토큰(검증 전 초안) → 보내지 않고 개수만 센다(핵심 결정 1).
- 정상 종료 → done{route, needs_review, refusal, sql, clarify, simulated, latency_ms{ttft,total}}.
- 요청 REQUEST_TIMEOUT_S(150초) 초과 → error(UPSTREAM_TIMEOUT), GraphRecursionError → error(INTERNAL), 그 밖 예외 → error.
SSE 줄 형식: `event: <type>` + `data: <JSON 한 줄>` (data 의 type = event 이름). sse-starlette EventSourceResponse 사용.

그래프는 별도 태스크(producer)에서 돌리고 큐로 이벤트를 받는다. 타임아웃이 소비자(전송) 쪽을
취소하지 않게 하고, 클라이언트가 끊기면 producer 를 취소한다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal, Union

import httpx
from fastapi import Body, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel, Field, RootModel
from sse_starlette import EventSourceResponse

from app.agents.common import AGENT_EVENT_NODES, Deps
from app.config import Settings
from app.agents.nl2sql.catalog import load_catalog
from app.agents.nl2sql.executor import ReadOnlyExecutor
from app.graph import build_graph
from app.llm import GatewayLLMProvider
from app.logging_setup import request_id_var, setup_logging
from app.tools.http import ToolFailure
from app.tools.toolbox import HttpToolBox

log = logging.getLogger("api")
_REQ_ID_OK = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._:-")


# ---------------------------------------------------------------------------
# 요청 스키마 (agent.yaml AgentRequest)
# ---------------------------------------------------------------------------
class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AgentRequest(BaseModel):
    conversation_id: uuid.UUID = Field(description="대화 ID(UUID)")
    message: str = Field(min_length=1, max_length=2000, description="사용자 질문",
                         examples=["EQP-03 데이터가 안 들어와요"])
    mode: Literal["operator"] = Field(description="FMC는 작업자 모드 하나(ADR-202)")
    history: list[HistoryTurn] = Field(default_factory=list, max_length=20, description="최근 대화(오래된 것부터, 최대 20)")


# ---------------------------------------------------------------------------
# Swagger(OpenAPI) 문서화 전용 모델 — agent.yaml StreamEvent·Error·Health
# ---------------------------------------------------------------------------
API_VERSION = "0.1.0"  # 계약 정본 agent.yaml info.version

API_DESCRIPTION = """\
FMC 멀티에이전트(F1 수집 진단 · F2 데이터 조회(NL2SQL) · F3 프로토콜 설명)를 실행하고 결과를 SSE 로 스트리밍한다.
chat-service 만 호출하는 **클러스터 내부 전용** 서비스다(외부 라우트 없음 → `kubectl port-forward` 로 접근).

- 계약 정본: `P3_설계/api/agent.yaml` (API 0.1.0)
- 응답은 `text/event-stream`. 이벤트 이름은 agent · token · citation · done · error 다섯 가지이고 `event` 이름 = data 의 `type`.
- SSE 줄 형식: `event: <이름>` + `data: <JSON 한 줄>` + 빈 줄. 정상 종료는 `done`, 실패는 `error` 이벤트로 끝난다.
- 형식 오류는 422 대신 **400 `BAD_REQUEST`** (`{code, message, request_id}`).
- Swagger UI 의 Try it out 으로 SSE 를 호출하면 스트림이 끝난 뒤 본문이 한꺼번에 보인다(실시간 확인은 `curl -N`).
"""

OPENAPI_TAGS = [
    {"name": "agent", "description": "에이전트 그래프 실행"},
    {"name": "ops", "description": "상태 확인"},
]

OPENAPI_SERVERS = [
    {"url": "/", "description": "지금 연 주소(kubectl port-forward 포함) — Swagger UI Try it out 기본값"},
    {"url": "http://fmc-agent.fmc-app.svc.cluster.local:8000", "description": "k3d 클러스터 내부(다른 파드에서)"},
]

RequestIdHeader = Annotated[
    str | None,
    Header(alias="X-Request-Id", description="api-gateway 가 부여한 요청 ID(선택). 없거나 형식이 틀리면 서버가 만든다"),
]


class AgentEvent(BaseModel):
    type: Literal["agent"]
    node: Literal["router", "diag_agent", "nl2sql_agent", "faq_agent", "critic", "clarify", "responder"]
    status: Literal["start", "end"]
    detail: str | None = None


class TokenEvent(BaseModel):
    type: Literal["token"]
    text: str


class CitationEvent(BaseModel):
    type: Literal["citation"]
    id: str = Field(description="F1 = 설비 ID#path, F2 = query#1, F3 = 청크 ID(문서ID#c번호)", examples=["EQP-03#path"])
    source_type: Literal["path_status", "alert", "query", "protocol", "guide"]
    title: str
    snippet: str | None = Field(default=None, description="답을 뒷받침하는 내용")
    score: float | None = Field(default=None, description="검색 점수(F3만). 도구 결과는 null")
    url: str | None = Field(default=None, description="공개 문서 출처 URL(F3)")


class LatencyMs(BaseModel):
    ttft: int | None = None
    total: int | None = None


class Refusal(BaseModel):
    kind: Literal["sql_rejected", "no_evidence"]
    reason: str


class ClarifyInfo(BaseModel):
    options: list[str] = Field(min_length=2, max_length=2)


class DoneEvent(BaseModel):
    type: Literal["done"]
    route: list[str] = Field(examples=[["router", "diag_agent", "critic", "responder"]])
    needs_review: bool | None = Field(default=None, description="critic 되돌림 상한(2회) 후에도 문제가 남았는지")
    refusal: Refusal | None = Field(default=None, description="SQL 거절·근거 없음(정상 응답)")
    sql: str | None = Field(default=None, description="F2에서 실제로 실행한 SQL 1개(FMC-F004-AC1)")
    clarify: ClarifyInfo | None = Field(default=None, description="되묻기 선택지 2개(FMC-F006-AC2)")
    simulated: bool = Field(description="가상 데이터 기반 응답이면 true(FMC-F007-AC3)")
    latency_ms: LatencyMs | None = None


class ErrorEvent(BaseModel):
    type: Literal["error"]
    code: Literal["UPSTREAM_TIMEOUT", "UPSTREAM_ERROR", "BAD_REQUEST", "INTERNAL"]
    message: str
    request_id: str


class StreamEvent(RootModel[Annotated[Union[AgentEvent, TokenEvent, CitationEvent, DoneEvent, ErrorEvent],
                                      Field(discriminator="type")]]):
    """SSE data 페이로드. event 이름과 type 값이 같다."""


class Error(BaseModel):
    code: str = Field(examples=["BAD_REQUEST"])
    message: str
    request_id: str


class Health(BaseModel):
    status: Literal["ok", "degraded", "down"]
    checks: dict[str, str] | None = Field(default=None, examples=[{"graph": "ok", "llm_key": "ok", "catalog": "ok"}])


_CID = "3f2b8c1e-5d4a-4b6f-9c2e-1a7d8e9f0b21"
AGENT_EXAMPLES = {
    "f1_diag": {"summary": "F1 수집 진단", "value": {"conversation_id": _CID, "message": "EQP-03 데이터가 안 들어와요", "mode": "operator"}},
    "f2_query": {"summary": "F2 데이터 조회(NL2SQL)", "value": {"conversation_id": _CID, "message": "EQP-03 알람 몇 건이에요?", "mode": "operator"}},
    "f3_protocol": {"summary": "F3 프로토콜 설명", "value": {"conversation_id": _CID, "message": "S6F11이 뭐예요?", "mode": "operator"}},
    "control_write": {"summary": "실패·통제(쓰기 요청 차단)", "value": {"conversation_id": _CID, "message": "알람 기록 지워줘", "mode": "operator"}},
}


def _patch_openapi(app: FastAPI):
    """기본 명세 보정: 자동 422 제거, SSE 200 응답을 text/event-stream 으로 옮김."""
    base_openapi = app.openapi

    def openapi() -> dict:
        if app.openapi_schema is None:
            schema = base_openapi()
            for path_item in schema.get("paths", {}).values():
                for op in path_item.values():
                    responses = op.get("responses", {})
                    responses.pop("422", None)
                    if op.get("operationId") == "streamAgent" and "200" in responses:
                        content = responses["200"].setdefault("content", {})
                        json_part = content.pop("application/json", {})
                        content["text/event-stream"] = json_part or {"schema": {"$ref": "#/components/schemas/StreamEvent"}}
            comps = schema.get("components", {}).get("schemas", {})
            for name in ("HTTPValidationError", "ValidationError"):
                comps.pop(name, None)
        return app.openapi_schema

    return openapi


def _request_id(request: Request) -> str:
    rid = request.headers.get("X-Request-Id", "")
    if rid and len(rid) <= 128 and set(rid) <= _REQ_ID_OK:
        return rid
    return str(uuid.uuid4())


def _sse(payload: dict) -> dict:
    return {"event": payload["type"], "data": json.dumps(payload, ensure_ascii=False)}


# ---------------------------------------------------------------------------
# 그래프 실행 → 이벤트 스트림
# ---------------------------------------------------------------------------
async def run_stream(graph, deps: Deps, body: AgentRequest, request_id: str):
    """SSE 이벤트(dict)를 차례로 내보내는 async generator. 단위 테스트도 이 함수를 직접 쓴다.

    클라이언트 연결이 끊기면 sse-starlette 가 이 generator 를 취소한다 → finally 에서 producer 취소.
    """
    request_id_var.set(request_id)  # generator 는 응답 태스크에서 돌므로 여기서 다시 설정
    settings = deps.settings
    started = time.perf_counter()
    queue: asyncio.Queue = asyncio.Queue()
    _END = object()

    history_msgs = [HumanMessage(content=t.content) if t.role == "user" else AIMessage(content=t.content)
                    for t in body.history]
    graph_input = {
        "messages": history_msgs + [HumanMessage(content=body.message)],
        "history": [t.model_dump() for t in body.history],
        "loop_count": 0, "refusal": None, "needs_review": False, "critique": None, "sql": None,
        "simulated": settings.simulated_data, "streamed": "", "cited_early": False,
        "retrieved": [], "facts": {}, "citations": [], "trace": [], "attempts": [],
    }
    config = {"recursion_limit": settings.recursion_limit}

    async def producer():
        try:
            async for mode, chunk in graph.astream(graph_input, config=config,
                                                   stream_mode=["updates", "messages", "custom"]):
                await queue.put((mode, chunk))
            await queue.put(_END)
        except BaseException as exc:  # CancelledError 포함 — 소비자에게 원인 전달
            await queue.put(exc)
            if isinstance(exc, asyncio.CancelledError):
                raise

    task = asyncio.create_task(producer())  # 현재 context(request_id) 를 복사해 노드·툴까지 전달
    route: list[str] = []
    needs_review = False
    final: dict = {"refusal": None, "sql": None, "simulated": settings.simulated_data, "clarify_options": None}
    ttft_ms: int | None = None
    dropped = 0
    deadline = started + settings.request_timeout_s
    try:
        while True:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise TimeoutError
            try:
                item = await asyncio.wait_for(queue.get(), timeout=min(remaining, 1.0))
            except TimeoutError:
                continue  # 1초마다 마감 확인
            if item is _END:
                break
            if isinstance(item, BaseException):
                raise item
            mode, chunk = item
            if mode == "custom":
                if chunk.get("type") == "token" and ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - started) * 1000)
                yield _sse(chunk)
            elif mode == "updates":
                for node, update in (chunk or {}).items():
                    route.append(node)
                    update = update or {}
                    if "needs_review" in update:
                        needs_review = bool(update["needs_review"])
                    for key in final:
                        if key in update:
                            final[key] = update[key]
                    if node in AGENT_EVENT_NODES:
                        detail = (update.get("trace") or [{}])[-1].get("detail", "")
                        yield _sse({"type": "agent", "node": node, "status": "end", "detail": detail[:300]})
            else:  # messages — 검증 전 워커 토큰은 버린다
                dropped += 1
        total_ms = int((time.perf_counter() - started) * 1000)
        latency = {"total": total_ms} | ({"ttft": ttft_ms} if ttft_ms is not None else {})
        done = {"type": "done", "route": route, "needs_review": needs_review, "refusal": final["refusal"],
                "sql": final["sql"], "simulated": bool(final["simulated"]), "latency_ms": latency}
        if final["clarify_options"]:
            done["clarify"] = {"options": final["clarify_options"]}
        log.info("stream_done", extra={"route": route, "needs_review": needs_review, "ttft_ms": ttft_ms,
                                       "total_ms": total_ms, "dropped_worker_tokens": dropped,
                                       "refusal": (final["refusal"] or {}).get("kind"), "stats": dict(deps.stats)})
        yield _sse(done)
    except TimeoutError:
        log.warning("stream_timeout", extra={"route": route, "timeout_s": settings.request_timeout_s})
        yield _sse({"type": "error", "code": "UPSTREAM_TIMEOUT",
                    "message": f"요청 처리 시간이 {settings.request_timeout_s:g}초를 넘었습니다", "request_id": request_id})
    except ToolFailure as exc:
        log.warning("tool_failed", extra={"route": route, "tool": exc.tool, "code": exc.code})
        yield _sse({"type": "error", "code": exc.event_code, "message": f"도구 오류({exc.tool}: {exc.code})",
                    "request_id": request_id})
    except GraphRecursionError:
        log.error("graph_recursion_limit", extra={"route": route, "limit": settings.recursion_limit})
        yield _sse({"type": "error", "code": "INTERNAL", "message": "그래프 실행 단계 상한(recursion_limit)을 넘었습니다",
                    "request_id": request_id})
    except Exception as exc:
        log.exception("stream_failed", extra={"route": route})
        code = "UPSTREAM_ERROR" if isinstance(exc, httpx.HTTPError) or "openai" in type(exc).__module__ else "INTERNAL"
        yield _sse({"type": "error", "code": code, "message": f"처리 중 오류: {type(exc).__name__}",
                    "request_id": request_id})
    finally:
        if not task.done():
            task.cancel()


# ---------------------------------------------------------------------------
# 앱
# ---------------------------------------------------------------------------
def create_app(deps: Deps | None = None) -> FastAPI:
    setup_logging()
    state: dict = {"deps": deps, "client": None}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if state["deps"] is None:
            settings = Settings.from_env()
            client = httpx.AsyncClient()
            state["client"] = client
            state["deps"] = Deps(settings=settings, llms=GatewayLLMProvider(settings),
                                 tools=HttpToolBox(client, settings.fmc_data_url, settings.retrieval_url,
                                                   settings.fmc_data_timeout_s, settings.retrieval_timeout_s),
                                 executor=ReadOnlyExecutor(settings), catalog=load_catalog(settings.schema_catalog_path))
            log.info("startup", extra={"llm_base_url": settings.llm_base_url, "fmc_data": settings.fmc_data_url,
                                       "retrieval": settings.retrieval_url, "pg": f"{settings.pg_host}:{settings.pg_port}/{settings.pg_db}",
                                       "pg_user": settings.pg_user, "key_set": bool(settings.litellm_master_key),
                                       "pg_password_set": bool(settings.pg_password)})
        state["graph"] = build_graph(state["deps"])
        yield
        if state["client"] is not None:
            await state["client"].aclose()

    # Swagger UI /docs · 명세 /openapi.json · ReDoc /redoc (FastAPI 기본값을 명시)
    app = FastAPI(
        title="fmc-agent API",
        version=API_VERSION,
        summary="FMC 멀티에이전트(라우터·진단·NL2SQL·프로토콜 설명) 실행과 SSE 이벤트 스트림 (클러스터 내부 전용)",
        description=API_DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        servers=OPENAPI_SERVERS,
        license_info={"name": "교육 실습용(비공개)", "identifier": "LicenseRef-Training"},
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.openapi = _patch_openapi(app)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        rid = _request_id(request)
        fields = ", ".join(".".join(str(p) for p in e.get("loc", [])[1:]) for e in exc.errors())
        return JSONResponse(status_code=400, headers={"X-Request-Id": rid},
                            content={"code": "BAD_REQUEST", "message": f"요청 형식 오류: {fields}", "request_id": rid})

    @app.post(
        "/v1/agent/stream",
        tags=["agent"],
        operation_id="streamAgent",
        summary="질문 하나에 대해 에이전트 그래프를 실행하고 이벤트를 스트리밍한다",
        description="응답은 `text/event-stream`. 이벤트 순서: agent(start/end) → citation → token → done "
                    "(실패 시 error 로 끝남). 각 이벤트 data 는 StreamEvent 중 하나다.",
        responses={
            200: {"model": StreamEvent, "description": "SSE 스트림. 각 이벤트의 data 는 StreamEvent 중 하나"},
            400: {"model": Error, "description": "요청 형식 오류(code=BAD_REQUEST, 필수 필드 누락·UUID 형식·mode 값 등)"},
            503: {"model": Error, "description": "하위 서비스(ai-gateway·fmc-data·retrieval-service) 사용 불가 — 계약 정의. "
                                               "현재 구현은 스트림 시작 후 오류를 SSE error 이벤트(UPSTREAM_ERROR·UPSTREAM_TIMEOUT)로 보낸다"},
        },
    )
    async def stream_agent(
        body: Annotated[AgentRequest, Body(openapi_examples=AGENT_EXAMPLES)],
        request: Request,
        x_request_id: RequestIdHeader = None,  # 문서화용 — 실제 값은 _request_id(request) 가 검사해 쓴다
    ):
        rid = _request_id(request)
        request_id_var.set(rid)
        log.info("stream_start", extra={"conversation_id": str(body.conversation_id),
                                        "message_len": len(body.message), "history": len(body.history)})
        gen = run_stream(state["graph"], state["deps"], body, rid)
        return EventSourceResponse(gen, headers={"X-Request-Id": rid}, ping=15)

    # 과제 프롬프트 표기(`POST /agent/stream`)용 별칭. 계약 정본 경로는 /v1/agent/stream 이라 명세에는 싣지 않는다.
    app.add_api_route("/agent/stream", stream_agent, methods=["POST"], include_in_schema=False)

    @app.get(
        "/healthz",
        tags=["ops"],
        operation_id="agentHealth",
        summary="준비 상태(readiness probe)",
        description="그래프가 만들어졌으면 200(LLM 키가 없으면 status=degraded), 아니면 503.",
        responses={
            200: {"model": Health, "description": "준비됨"},
            404: {"model": Error, "description": "경로 없음(잘못된 프로브 경로) — 계약 정의. 라우팅 계층 응답이라 이 operation 이 직접 내지 않는다"},
            503: {"model": Health, "description": "준비 안 됨"},
        },
    )
    async def healthz():
        ready = state.get("graph") is not None
        deps = state["deps"]
        checks = {"graph": "ok" if ready else "down",
                  "llm_key": "ok" if deps and (deps.settings.litellm_master_key or deps.settings.llm_base_url_override
                                               or not isinstance(deps.llms, GatewayLLMProvider)) else "missing",
                  "catalog": "ok" if deps and deps.catalog.get("tables") else "missing"}
        status = "ok" if ready and all(v == "ok" for v in checks.values()) else ("degraded" if ready else "down")
        return JSONResponse(status_code=200 if ready else 503, content={"status": status, "checks": checks})

    return app


app = create_app()
