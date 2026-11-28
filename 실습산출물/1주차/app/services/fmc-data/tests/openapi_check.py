"""계약(OpenAPI) 스키마 검증기 — 응답 구조·필수 필드·기본 타입·열거값 확인용. 표준 라이브러리만 쓴다.

출처(J-6 복사): 리테일 실습산출물/1주차/app/services/retrieval-service/tests/openapi_check.py 의 resolve·_type_ok·validate·iter_operations.
수정: 계약 yaml은 PyYAML(dev 의존성)로 읽으므로 줄 단위 파서는 옮기지 않았다.
"""

from __future__ import annotations

HTTP_METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")


def resolve(schema: dict, spec: dict) -> dict:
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
    return True


def validate(instance, schema: dict, spec: dict, path: str = "$") -> list[str]:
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
            return errors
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


def iter_operations(spec: dict):
    for path, item in spec.get("paths", {}).items():
        for method, op in item.items():
            if method in HTTP_METHODS:
                yield method, path, op
