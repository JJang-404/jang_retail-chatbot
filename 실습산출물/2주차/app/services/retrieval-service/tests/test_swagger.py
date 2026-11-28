"""Swagger(OpenAPI) 적용 확인과 명세 기반 API 테스트.

출처(J-6): 리테일 tests/test_swagger.py 를 복사한 뒤 수정 — 그래프 operation·가짜 그래프 삭제, 계약을 FMC
``P3_설계/api/retrieval.yaml``(0.1.0)로, 요청 예시를 FMC 질의로 바꿨다.

요구: "모든 백엔드 서비스에 Swagger 를 적용하고 Swagger-UI 를 확인, 단위 테스트 시 Swagger 를 통한 API 테스트도 수행".

| 테스트 | 확인하는 것 |
|---|---|
| ``test_swagger_ui_and_spec_served`` | ``GET /docs`` 200 + swagger-ui HTML, ``GET /openapi.json`` 200·OpenAPI 3.x, ``GET /redoc`` 200 |
| ``test_spec_quality`` | info(title·version·description), operation 마다 summary·operationId·200 응답 스키마·오류 응답, 요청 예시, 자동 422 없음 |
| ``test_every_operation_via_openapi`` | ``/openapi.json`` 을 받아 **모든 operation × 모든 요청 예시**를 TestClient 로 호출 → 상태 코드가 명세 responses 에 있고 JSON 이 명세 스키마(required·타입·enum)를 만족, 커버리지 100% |
| ``test_invalid_body_returns_spec_error`` | 필수 필드를 뺀 본문 → 명세에 정의된 400(Error 스키마), 422 아님 |
| ``test_spec_matches_contract`` | 명세 경로·메서드·operationId·info.version ↔ 계약 ``P3_설계/api/retrieval.yaml`` 일치, 계약 응답 코드 ⊆ 명세 |

모든 호출은 가짜 백엔드(``test_api`` 의 FakeEmbedder·FakeLexical·FakeVector + 적재용 확장)로 처리한다.
실제 ES·Qdrant·AI Gateway 에는 붙지 않는다(네트워크 없음). 결과 표는 ``uv run pytest -s tests/test_swagger.py`` 로 본다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openapi_check import (
    contract_operations,
    contract_version,
    example_bodies,
    iter_operations,
    parse_sse,  # noqa: F401  (retrieval 에는 SSE 엔드포인트가 없다 — 두 서비스 도우미를 같게 유지)
    print_table,
    request_schema,
    response_schema,
    validate,
)
from test_api import FakeEmbedder, FakeLexical, FakeVector

from retrieval_service.config import Settings
from retrieval_service.main import create_app
from retrieval_service.service import Backends

# tests → retrieval-service → services → app → 1주차(ROOT)
CONTRACT = Path(__file__).resolve().parents[4] / "P3_설계" / "api" / "retrieval.yaml"


# ---------------------------------------------------------------------------
# 가짜 백엔드 확장 — 적재(ingest)·상태(healthz ok)·프로모션 사실까지 네트워크 없이 응답
# ---------------------------------------------------------------------------
class IngestLexical(FakeLexical):
    def index_chunks(self, chunks):
        return {"indexed": len(chunks), "pruned": 0, "count": len(chunks)}


class IngestVector(FakeVector):
    def upsert_chunks(self, chunks, vectors):
        assert len(chunks) == len(vectors)
        return {"indexed": len(chunks), "pruned": 0, "count": len(chunks)}

    def health(self):
        return "ok"


def make_client() -> TestClient:
    s = Settings(threshold=0.6, es_url="http://es", qdrant_url="http://qd", embed_dim=4)
    assert Path(s.seed_dir).is_dir(), f"적재 테스트용 시드 폴더가 없음: {s.seed_dir}"  # 저장소 app/data/seed
    b = Backends(FakeEmbedder(), IngestLexical(), IngestVector())
    return TestClient(create_app(s, b))


@pytest.fixture(scope="module")
def client():
    with make_client() as c:
        yield c


@pytest.fixture(scope="module")
def spec(client) -> dict:
    r = client.get("/openapi.json")
    assert r.status_code == 200
    return r.json()


# ---------------------------------------------------------------------------
# 1. Swagger UI·명세 제공
# ---------------------------------------------------------------------------
def test_swagger_ui_and_spec_served(client):
    docs = client.get("/docs")
    assert docs.status_code == 200 and docs.headers["content-type"].startswith("text/html")
    assert "swagger-ui" in docs.text and "/openapi.json" in docs.text  # Swagger UI 가 이 명세를 읽는다
    spec = client.get("/openapi.json")
    assert spec.status_code == 200 and spec.headers["content-type"].startswith("application/json")
    assert spec.json()["openapi"].startswith("3.")
    redoc = client.get("/redoc")
    assert redoc.status_code == 200 and "redoc" in redoc.text.lower()


def test_spec_quality(spec):
    info = spec["info"]
    assert info["title"] == "retrieval-service API" and info["version"] and info["description"]
    rows = []
    for method, path, op in iter_operations(spec):
        assert op.get("summary") and op.get("operationId"), (method, path)
        assert "422" not in op["responses"], f"{op['operationId']}: 형식 오류는 400 으로 응답하므로 422 를 적지 않는다"
        ok = op["responses"]["200"]
        assert ok["content"]["application/json"]["schema"].get("$ref"), f"{op['operationId']}: 200 응답 모델 없음"
        errors = [c for c in op["responses"] if c[0] in "45"]
        assert errors, f"{op['operationId']}: 오류 응답 정의 없음"
        examples = [n for n, _ in example_bodies(op, spec)]
        if op.get("requestBody"):
            assert examples, f"{op['operationId']}: 요청 예시 없음"
        rows.append([f"{method.upper()} {path}", op["operationId"], ", ".join(op["responses"]), ", ".join(examples) or "-"])
    print_table("retrieval-service 명세 operation", ["메서드·경로", "operationId", "응답 코드", "요청 예시"], rows)
    hybrid = spec["paths"]["/v1/search/hybrid"]["post"]
    first = example_bodies(hybrid, spec)[0][1]
    assert first == {"query": "S6F11이 뭐예요?", "k": 5}
    assert "/search/hybrid" not in spec["paths"] and "/ingest/seed" not in spec["paths"]  # 별칭은 명세에 싣지 않음


# ---------------------------------------------------------------------------
# 2. 명세 기반 API 테스트 — 모든 operation 순회
# ---------------------------------------------------------------------------
def test_every_operation_via_openapi(client, spec, capsys):
    called: set[str] = set()
    rows = []
    for method, path, op in iter_operations(spec):
        cases = example_bodies(op, spec) or [("no-body", None)]
        for name, body in cases:
            rid = f"swagger-{op['operationId']}-{name}"
            r = client.request(method.upper(), path, json=body, headers={"X-Request-Id": rid})
            schema, media = response_schema(op, r.status_code, r.headers.get("content-type", ""), spec)
            assert schema is not None, f"{op['operationId']}: 응답 media type {r.headers.get('content-type')} 이 명세({media})에 없음"
            errors = validate(r.json(), schema, spec)
            assert not errors, f"{op['operationId']}/{name}: 응답이 명세 스키마와 다름 {errors[:5]}"
            assert r.headers["X-Request-Id"] == rid
            # 예시 요청은 모두 정상(200)이어야 한다 — 가짜 백엔드는 정상 응답하도록 구성
            assert r.status_code == 200, f"{op['operationId']}/{name}: {r.status_code} {r.text[:200]}"
            summary = _summary(op["operationId"], r.json())
            rows.append([op["operationId"], f"{method.upper()} {path}", name, r.status_code, media, "통과", summary])
        called.add(op["operationId"])
    spec_ops = {op["operationId"] for _, _, op in iter_operations(spec)}
    rows.append(["**합계**", "", "", "", "", f"{len(called)}/{len(spec_ops)} operation", f"커버리지 {len(called) / len(spec_ops):.0%}"])
    with capsys.disabled():
        print_table("retrieval-service — Swagger(OpenAPI) 기반 API 테스트",
                    ["operationId", "메서드·경로", "요청 예시", "상태", "media type", "스키마 검증", "응답 요약"], rows)
    assert called == spec_ops, f"호출하지 않은 operation: {spec_ops - called}"


def _summary(op_id: str, body: dict) -> str:
    if op_id == "searchHybrid":
        return f"hits={len(body['hits'])} top={body['top_score']} passed={body['threshold_passed']}"
    if op_id == "ingestSeed":
        return f"chunks={body['chunks']['total']} es={body['elasticsearch']['count']} qdrant={body['qdrant']['count']}"
    if op_id == "retrievalHealth":
        return f"status={body['status']}"
    return ""


def test_invalid_body_returns_spec_error(client, spec):
    rows = []
    for method, path, op in iter_operations(spec):
        schema = request_schema(op, spec)
        if not schema:
            continue
        body = dict(example_bodies(op, spec)[0][1])
        required = schema.get("required", [])
        if required:
            dropped = required[0]
            body.pop(dropped)
        else:
            continue
        r = client.request(method.upper(), path, json=body, headers={"X-Request-Id": "swagger-bad"})
        assert "422" not in op["responses"]
        err_schema, _ = response_schema(op, r.status_code, r.headers["content-type"], spec)  # 명세에 정의된 코드인지
        assert r.status_code == 400, r.text
        assert not validate(r.json(), err_schema, spec)
        assert r.json()["code"] == "BAD_INPUT" and r.json()["request_id"] == "swagger-bad"
        rows.append([op["operationId"], f"'{dropped}' 제거", r.status_code, r.json()["code"]])
    assert rows, "본문이 있는 operation 이 없음"
    print_table("잘못된 본문 → 명세 오류 응답", ["operationId", "변형", "상태", "code"], rows)


# ---------------------------------------------------------------------------
# 3. 계약 yaml 대조
# ---------------------------------------------------------------------------
def test_spec_matches_contract(spec):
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
    print_table("명세 ↔ 계약 retrieval.yaml", ["메서드·경로", "계약 operationId", "명세 operationId", "계약 응답", "명세 응답",
                                             "명세에만 있는 응답"], rows)
    assert set(contract) == set(impl), f"경로·메서드 불일치: 계약만 {set(contract) - set(impl)}, 명세만 {set(impl) - set(contract)}"
    for key in contract:
        assert contract[key]["operationId"] == impl[key]["operationId"], key
        assert contract[key]["responses"] <= impl[key]["responses"], (key, contract[key]["responses"] - impl[key]["responses"])
    assert spec["info"]["version"] == contract_version(CONTRACT)


def test_validator_detects_violations(spec):
    """검증기가 빈 통과만 내지 않는지 — 필수 누락·enum·타입 위반을 잡는다."""
    hit_ref = {"$ref": "#/components/schemas/HybridResult"}
    assert validate({"hits": [], "top_score": 0.7, "threshold": 0.6, "threshold_passed": True}, hit_ref, spec) == []
    errs = validate({"hits": [{"chunk_id": "X", "doc_type": "faq"}], "top_score": "high", "threshold": 0.6}, hit_ref, spec)
    text = " ".join(errs)
    assert "threshold_passed" in text and "top_score" in text and "faq" in text and "source_url" in text
    assert validate({"status": "fine"}, {"$ref": "#/components/schemas/Health"}, spec)
