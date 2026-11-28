"""Swagger(OpenAPI) 기반 API 테스트용 도우미 (W1-P4-02 보완). 외부 의존성 없이 표준 라이브러리만 쓴다.

- ``validate(instance, schema, spec)``: 명세 스키마의 ``$ref``·``type``·``required``·``enum``·``const``·
  ``properties``·``items``·``additionalProperties``·``anyOf``/``oneOf``/``allOf`` 만 검사하는 작은 검증기.
  (형식 ``format``·길이·패턴은 검사하지 않는다 — 응답 구조·필수 필드·기본 타입·열거값 확인이 목적)
- ``iter_operations(spec)``: 명세의 모든 operation 을 (method, path, operation) 로 순회.
- ``example_bodies(op)``: requestBody 의 ``examples``(Swagger UI 드롭다운) → ``example`` → 스키마 ``examples`` 순으로 본문 예시를 꺼낸다.
- ``contract_operations(yaml_path)``: 계약 yaml 의 ``paths`` 아래 경로·메서드·operationId·응답 코드를 읽는다.
  (retrieval-service 에는 PyYAML 이 없어 새 의존성을 넣지 않고, 계약 파일의 2칸 들여쓰기 구조만 읽는 줄 단위 파서를 쓴다)
- ``parse_sse(text)``: ``event:``/``data:`` 블록 → (이벤트 이름, data JSON) 목록.
- ``print_table(rows)``: 결과 표를 Markdown 형식으로 출력.

agent-orchestrator 의 ``app/tests/openapi_check.py`` 와 같은 내용이다(서비스 폴더 사이 import 금지 — R-9).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

HTTP_METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


# ---------------------------------------------------------------------------
# 스키마 검증기
# ---------------------------------------------------------------------------
def resolve(schema: dict, spec: dict) -> dict:
    """``{"$ref": "#/components/schemas/X"}`` 를 실제 스키마로 바꾼다(연쇄 참조도 따라간다)."""
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        assert ref.startswith("#/"), f"외부 $ref 는 지원하지 않음: {ref}"
        node = spec
        for part in ref[2:].split("/"):
            node = node[part]
        extra = {k: v for k, v in schema.items() if k != "$ref"}
        schema = {**node, **extra}
        seen += 1
        assert seen < 50, f"$ref 순환: {ref}"
    return schema


def _type_ok(value, t: str) -> bool:
    if t == "null":
        return value is None
    if t == "boolean":
        return isinstance(value, bool)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "string":
        return isinstance(value, str)
    if t == "array":
        return isinstance(value, list)
    if t == "object":
        return isinstance(value, dict)
    return True  # 모르는 타입은 통과


def validate(instance, schema: dict, spec: dict, path: str = "$") -> list[str]:
    """instance 가 schema 를 만족하면 빈 목록, 아니면 오류 메시지 목록."""
    schema = resolve(schema or {}, spec)
    errors: list[str] = []

    if "allOf" in schema:
        for sub in schema["allOf"]:
            errors += validate(instance, sub, spec, path)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            branch_errors = [validate(instance, sub, spec, path) for sub in schema[key]]
            ok = sum(1 for e in branch_errors if not e)
            if ok == 0:
                best = min(branch_errors, key=len)
                errors.append(f"{path}: {key} 중 맞는 스키마 없음 (가장 가까운 후보 오류: {best[:3]})")
            elif key == "oneOf" and ok > 1:
                errors.append(f"{path}: oneOf 중 {ok}개가 동시에 맞음")
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: const {schema['const']!r} 이어야 함, 실제 {instance!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: enum {schema['enum']} 중 하나여야 함, 실제 {instance!r}")
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(instance, t) for t in types):
            errors.append(f"{path}: type {types} 이어야 함, 실제 {type(instance).__name__}")
            return errors  # 타입이 다르면 하위 검사는 의미 없음

    if isinstance(instance, dict):
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: 필수 필드 '{name}' 없음")
        props = schema.get("properties", {})
        for name, value in instance.items():
            if name in props:
                errors += validate(value, props[name], spec, f"{path}.{name}")
            else:
                extra = schema.get("additionalProperties", True)
                if extra is False:
                    errors.append(f"{path}: 정의되지 않은 필드 '{name}'")
                elif isinstance(extra, dict):
                    errors += validate(value, extra, spec, f"{path}.{name}")
    if isinstance(instance, list) and "items" in schema:
        for i, item in enumerate(instance):
            errors += validate(item, schema["items"], spec, f"{path}[{i}]")
    return errors


# ---------------------------------------------------------------------------
# 명세 순회
# ---------------------------------------------------------------------------
def iter_operations(spec: dict):
    for path, item in spec.get("paths", {}).items():
        for method, op in item.items():
            if method in HTTP_METHODS:
                yield method, path, op


def request_schema(op: dict, spec: dict) -> dict | None:
    body = op.get("requestBody")
    if not body:
        return None
    media = body.get("content", {}).get("application/json", {})
    return resolve(media.get("schema", {}), spec)


def example_bodies(op: dict, spec: dict) -> list[tuple[str, dict]]:
    """명세에 적힌 요청 예시 목록 [(예시 이름, 본문)]. requestBody 가 없으면 빈 목록."""
    body = op.get("requestBody")
    if not body:
        return []
    media = body.get("content", {}).get("application/json", {})
    if media.get("examples"):
        return [(name, ex["value"]) for name, ex in media["examples"].items()]
    if "example" in media:
        return [("example", media["example"])]
    schema = resolve(media.get("schema", {}), spec)
    if schema.get("examples"):
        return [(f"schema.examples[{i}]", ex) for i, ex in enumerate(schema["examples"])]
    raise AssertionError(f"{op.get('operationId')}: 요청 본문 예시가 명세에 없음")


def response_schema(op: dict, status: int, content_type: str, spec: dict) -> tuple[dict | None, str]:
    """(응답 스키마, 명세에 적힌 media type). 상태 코드가 명세에 없으면 AssertionError."""
    responses = op.get("responses", {})
    resp = responses.get(str(status))
    assert resp is not None, f"{op.get('operationId')}: 상태 코드 {status} 가 명세 responses {list(responses)} 에 없음"
    content = resp.get("content", {})
    base = content_type.split(";")[0].strip()
    if base in content:
        return content[base].get("schema"), base
    return None, ",".join(content)


# ---------------------------------------------------------------------------
# 계약 yaml(경로·메서드·operationId·응답 코드) 줄 단위 파서
# ---------------------------------------------------------------------------
_KEY = re.compile(r"^(?P<indent> *)(?P<key>'[^']*'|\"[^\"]*\"|[^:#\s][^:#]*?):(?:\s+(?P<value>.*))?$")


def contract_operations(yaml_path: Path) -> dict[tuple[str, str], dict]:
    """{(method, path): {"operationId": str|None, "responses": set[str]}} — ``paths:`` 블록만 읽는다."""
    ops: dict[tuple[str, str], dict] = {}
    in_paths = False
    cur_path = cur_key = section = None
    for raw in Path(yaml_path).read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = _KEY.match(raw)
        if not m:
            continue
        indent = len(m.group("indent"))
        key = m.group("key").strip("'\"")
        value = (m.group("value") or "").strip()
        if indent == 0:
            in_paths = key == "paths"
            continue
        if not in_paths:
            continue
        if indent == 2:
            cur_path, cur_key, section = key, None, None
        elif indent == 4 and cur_path and key in HTTP_METHODS:
            cur_key = (key, cur_path)
            ops[cur_key] = {"operationId": None, "responses": set()}
            section = None
        elif indent == 6 and cur_key:
            section = key
            if key == "operationId":
                ops[cur_key]["operationId"] = value.strip("'\"")
        elif indent == 8 and cur_key and section == "responses":
            ops[cur_key]["responses"].add(key)
    return ops


def contract_version(yaml_path: Path) -> str | None:
    in_info = False
    for raw in Path(yaml_path).read_text(encoding="utf-8").splitlines():
        m = _KEY.match(raw)
        if not m:
            continue
        indent, key = len(m.group("indent")), m.group("key")
        if indent == 0:
            in_info = key == "info"
        elif in_info and indent == 2 and key == "version":
            return (m.group("value") or "").strip("'\" ")
    return None


# ---------------------------------------------------------------------------
# SSE·표
# ---------------------------------------------------------------------------
def parse_sse(raw: str) -> list[tuple[str, dict]]:
    out = []
    for block in raw.replace("\r\n", "\n").split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln and not ln.startswith(":")]
        if not lines:
            continue
        event = next((ln[len("event:"):].strip() for ln in lines if ln.startswith("event:")), "message")
        data = "".join(ln[len("data:"):].strip() for ln in lines if ln.startswith("data:"))
        out.append((event, json.loads(data)))
    return out


def print_table(title: str, header: list[str], rows: list[list]) -> str:
    lines = [f"\n### {title}", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    text = "\n".join(lines)
    print(text)
    return text
