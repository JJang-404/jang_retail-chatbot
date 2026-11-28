"""(출처: 리테일 agent-orchestrator test_swagger.py 복사 후 FMC 로 교체, J-6) Swagger(OpenAPI) 적용 확인과 명세 기반 API 테스트 (W1-P4-02 보완, 강사 추가 요구).

요구: "모든 백엔드 서비스에 Swagger 를 적용하고 Swagger-UI 를 확인, 단위 테스트 시 Swagger 를 통한 API 테스트도 수행".

| 테스트 | 확인하는 것 |
|---|---|
| ``test_swagger_ui_and_spec_served`` | ``GET /docs`` 200 + swagger-ui HTML, ``GET /openapi.json`` 200·OpenAPI 3.x, ``GET /redoc`` 200 |
| ``test_spec_quality`` | info(title·version·description), operation 마다 summary·operationId·200 응답 스키마·오류 응답, 요청 예시, SSE 200 = ``text/event-stream``, 자동 422 없음 |
| ``test_every_operation_via_openapi`` | ``/openapi.json`` 을 받아 **모든 operation × 모든 요청 예시**를 호출 → 상태 코드가 명세 responses 에 있고, JSON 은 명세 스키마를, SSE 는 ``text/event-stream`` + 이벤트마다 ``StreamEvent`` 스키마 + 마지막 ``done`` 을 만족, 커버리지 100% |
| ``test_invalid_body_returns_spec_error`` | 필수 필드를 뺀 본문 → 명세에 정의된 400(Error 스키마), 422 아님 |
| ``test_spec_matches_contract`` | 명세 경로·메서드·operationId·info.version ↔ 계약 ``P3_설계/api/agent.yaml`` 일치, 계약 응답 코드 ⊆ 명세 |

호출은 기존 가짜 LLM(ScriptedLLM)·가짜 툴(FakeToolBox)로 처리하고, conftest 의 ``no_network`` 가 소켓 연결을 막는다
(실제 LLM·retrieval·catalog 호출 없음). 결과 표는 ``uv run pytest -s app/tests/test_swagger.py`` 로 본다.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from langchain_core.messages import BaseMessage

from app.api import create_app
from app.tests.conftest import make_deps
from app.tests.fakes import ScriptedLLM, router_json
from app.tests.openapi_check import (
    contract_operations,
    contract_version,
    example_bodies,
    iter_operations,
    parse_sse,
    print_table,
    request_schema,
    response_schema,
    validate,
)

# app/tests → app → fmc-agent → services → app → 1주차(ROOT)
CONTRACT = Path(__file__).resolve().parents[5] / "P3_설계" / "api" / "agent.yaml"


def _router(messages: list[BaseMessage]) -> str:
    """질문 키워드로 시나리오를 고르는 가짜 라우터 — 예시마다 의도한 경로(F1·F2·F3)를 타게 한다."""
    last = str(messages[-1].content)
    return router_json("F3") if "S6F11" in last else router_json("F2") if "몇 건" in last else router_json("F1")


async def _call(method: str, path: str, body: dict | None = None, headers: dict | None = None) -> httpx.Response:
    """앱 하나를 lifespan 과 함께 띄워 요청 1건을 보낸다(가짜 LLM·가짜 툴, 네트워크 없음)."""
    app = create_app(make_deps(ScriptedLLM({"router": _router})))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, json=body, headers=headers or {})


@pytest.fixture
async def spec() -> dict:
    r = await _call("GET", "/openapi.json")
    assert r.status_code == 200
    return r.json()


# ---------------------------------------------------------------------------
# 1. Swagger UI·명세 제공
# ---------------------------------------------------------------------------
async def test_swagger_ui_and_spec_served():
    docs = await _call("GET", "/docs")
    assert docs.status_code == 200 and docs.headers["content-type"].startswith("text/html")
    assert "swagger-ui" in docs.text and "/openapi.json" in docs.text
    spec = await _call("GET", "/openapi.json")
    assert spec.status_code == 200 and spec.headers["content-type"].startswith("application/json")
    assert spec.json()["openapi"].startswith("3.")
    redoc = await _call("GET", "/redoc")
    assert redoc.status_code == 200 and "redoc" in redoc.text.lower()


async def test_spec_quality(spec):
    info = spec["info"]
    assert info["title"] == "fmc-agent API" and info["version"] and info["description"]
    rows = []
    for method, path, op in iter_operations(spec):
        assert op.get("summary") and op.get("operationId"), (method, path)
        assert "422" not in op["responses"], f"{op['operationId']}: 형식 오류는 400 으로 응답하므로 422 를 적지 않는다"
        ok_content = op["responses"]["200"]["content"]
        media = next(iter(ok_content))
        assert ok_content[media]["schema"].get("$ref"), f"{op['operationId']}: 200 응답 모델 없음"
        assert [c for c in op["responses"] if c[0] in "45"], f"{op['operationId']}: 오류 응답 정의 없음"
        examples = [n for n, _ in example_bodies(op, spec)]
        if op.get("requestBody"):
            assert examples, f"{op['operationId']}: 요청 예시 없음"
        rows.append([f"{method.upper()} {path}", op["operationId"], media, ", ".join(op["responses"]),
                     ", ".join(examples) or "-"])
    print_table("fmc-agent 명세 operation", ["메서드·경로", "operationId", "200 media type", "응답 코드", "요청 예시"], rows)
    stream = spec["paths"]["/v1/agent/stream"]["post"]
    assert list(stream["responses"]["200"]["content"]) == ["text/event-stream"]
    assert stream["responses"]["200"]["content"]["text/event-stream"]["schema"] == {"$ref": "#/components/schemas/StreamEvent"}
    event_schema = spec["components"]["schemas"]["StreamEvent"]
    assert event_schema["discriminator"]["propertyName"] == "type"
    assert set(event_schema["discriminator"]["mapping"]) == {"agent", "token", "citation", "done", "error"}
    first = example_bodies(stream, spec)[0][1]
    assert set(first) == {"conversation_id", "message", "mode"} and first["mode"] == "operator"


# ---------------------------------------------------------------------------
# 2. 명세 기반 API 테스트 — 모든 operation 순회
# ---------------------------------------------------------------------------
async def test_every_operation_via_openapi(spec, capsys):
    called: set[str] = set()
    rows = []
    for method, path, op in iter_operations(spec):
        cases = example_bodies(op, spec) or [("no-body", None)]
        for name, body in cases:
            rid = f"swagger-{op['operationId']}-{name}"
            r = await _call(method.upper(), path, body, {"X-Request-Id": rid})
            assert r.status_code == 200, f"{op['operationId']}/{name}: {r.status_code} {r.text[:200]}"
            schema, media = response_schema(op, r.status_code, r.headers.get("content-type", ""), spec)
            assert schema is not None, f"{op['operationId']}: 응답 media type {r.headers.get('content-type')} 이 명세({media})에 없음"
            if media == "text/event-stream":
                events = parse_sse(r.text)
                assert events, "SSE 이벤트 없음"
                for event, data in events:
                    assert event == data["type"], "event 이름 = data.type"
                    errors = validate(data, schema, spec)
                    assert not errors, f"{op['operationId']}/{name}: {event} 이벤트가 StreamEvent 스키마와 다름 {errors[:5]}"
                types = [e for e, _ in events]
                assert types[-1] == "done" and "error" not in types, types
                done = events[-1][1]
                summary = f"events={len(events)} ({', '.join(sorted(set(types)))}) route={'→'.join(done['route'])}"
                assert r.headers["x-request-id"] == rid  # SSE 응답은 요청 ID 를 헤더로 돌려준다(healthz 는 대상 아님)
            else:
                errors = validate(r.json(), schema, spec)
                assert not errors, f"{op['operationId']}/{name}: 응답이 명세 스키마와 다름 {errors[:5]}"
                summary = f"status={r.json()['status']}"
            rows.append([op["operationId"], f"{method.upper()} {path}", name, r.status_code, media, "통과", summary])
        called.add(op["operationId"])
    spec_ops = {op["operationId"] for _, _, op in iter_operations(spec)}
    rows.append(["**합계**", "", "", "", "", f"{len(called)}/{len(spec_ops)} operation", f"커버리지 {len(called) / len(spec_ops):.0%}"])
    with capsys.disabled():
        print_table("fmc-agent — Swagger(OpenAPI) 기반 API 테스트",
                    ["operationId", "메서드·경로", "요청 예시", "상태", "media type", "스키마 검증", "응답 요약"], rows)
    assert called == spec_ops, f"호출하지 않은 operation: {spec_ops - called}"


async def test_invalid_body_returns_spec_error(spec):
    rows = []
    for method, path, op in iter_operations(spec):
        schema = request_schema(op, spec)
        if not schema:
            continue
        for dropped in schema.get("required", []):  # 필수 필드를 하나씩 빼 본다
            body = dict(example_bodies(op, spec)[0][1])
            body.pop(dropped)
            r = await _call(method.upper(), path, body, {"X-Request-Id": "swagger-bad"})
            assert "422" not in op["responses"]
            err_schema, _ = response_schema(op, r.status_code, r.headers["content-type"], spec)  # 명세에 정의된 코드인지
            assert r.status_code == 400, r.text
            assert not validate(r.json(), err_schema, spec)
            assert r.json()["code"] == "BAD_REQUEST" and r.json()["request_id"] == "swagger-bad"
            rows.append([op["operationId"], f"'{dropped}' 제거", r.status_code, r.json()["code"]])
    assert rows, "필수 필드가 있는 본문 operation 이 없음"
    print_table("잘못된 본문 → 명세 오류 응답", ["operationId", "변형", "상태", "code"], rows)


def test_validator_detects_violations():
    """검증기가 빈 통과만 내지 않는지 — 판별 유니온·필수 누락·enum 위반을 잡는다."""
    spec = create_app(make_deps()).openapi()
    ev = {"$ref": "#/components/schemas/StreamEvent"}
    assert validate({"type": "done", "route": ["router"], "needs_review": False, "simulated": True}, ev, spec) == []
    assert validate({"type": "done", "route": ["router"]}, ev, spec)  # simulated 누락
    assert validate({"type": "agent", "node": "router", "status": "start"}, ev, spec) == []
    assert validate({"type": "agent", "node": "hacker", "status": "start"}, ev, spec)  # enum 밖 노드
    assert validate({"type": "done"}, ev, spec)  # route 누락
    assert validate({"type": "error", "code": "OOPS", "message": "m", "request_id": "r"}, ev, spec)
    assert validate({"type": "unknown"}, ev, spec)


# ---------------------------------------------------------------------------
# 3. 계약 yaml 대조
# ---------------------------------------------------------------------------
async def test_spec_matches_contract(spec):
    if not CONTRACT.is_file():
        pytest.skip(f"계약 파일 없음(이미지 안 등 저장소 밖 실행): {CONTRACT}")
    contract = contract_operations(CONTRACT)
    impl = {(m, p): {"operationId": op["operationId"], "responses": set(op["responses"])}
            for m, p, op in iter_operations(spec)}
    rows = []
    for key in sorted(set(contract) | set(impl), key=lambda k: k[1]):
        c, i = contract.get(key), impl.get(key)
        extra = sorted(i["responses"] - c["responses"]) if c and i else []
        rows.append([f"{key[0].upper()} {key[1]}", c and c["operationId"], i and i["operationId"],
                     ", ".join(sorted(c["responses"])) if c else "-", ", ".join(sorted(i["responses"])) if i else "-",
                     ", ".join(extra) or "-"])
    print_table("명세 ↔ 계약 agent.yaml", ["메서드·경로", "계약 operationId", "명세 operationId", "계약 응답", "명세 응답",
                                         "명세에만 있는 응답"], rows)
    assert set(contract) == set(impl), f"경로·메서드 불일치: 계약만 {set(contract) - set(impl)}, 명세만 {set(impl) - set(contract)}"
    for key in contract:
        assert contract[key]["operationId"] == impl[key]["operationId"], key
        assert contract[key]["responses"] <= impl[key]["responses"], (key, contract[key]["responses"] - impl[key]["responses"])
    assert spec["info"]["version"] == contract_version(CONTRACT)
