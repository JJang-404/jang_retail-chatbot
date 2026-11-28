"""계약(contract/schema.yaml) 읽기·검사. 시뮬레이터와 변환기가 같은 검사기를 쓴다."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import yaml
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(
    os.environ.get("FMC_SCHEMA_PATH", Path(__file__).resolve().parents[2] / "contract" / "schema.yaml")
)

# 필수 필드와 순서. 테스트가 schema.yaml의 required와 같은지 검사한다.
# 다른 서비스(fmc-secsgem-lab·fmc-fdc-lab)가 TRACE_FIELDS·HEARTBEAT_FIELDS를 "v0.1 생산자가 내는 필드"로 import해
# 자기 출력과 비교한다 — 그래서 이 두 목록은 v0.1 필수 필드 그대로 두고 바꾸지 않는다(추가만 규칙).
COMMON_FIELDS = [
    "schema_version", "record_type", "collect_id", "equipment_id", "collector_id", "collector_seq",
    "event_ts", "sent_ts", "received_ts", "is_simulated", "source",
]
TRACE_FIELDS = COMMON_FIELDS + [
    "link_id", "chamber_id", "svid", "sensor_name", "value", "unit",
    "lot_id", "wafer_id", "slot_no", "recipe_id", "step_id", "step_no",
]
HEARTBEAT_FIELDS = COMMON_FIELDS + ["hop_id", "hop_kind", "hb_kind", "expected_interval_s"]
SOURCE_FIELDS = ["kind", "name", "version", "ref"]

# v0.2 — 새 레코드 종류 event의 필수 필드(새 종류라 처음부터 필수로 정함)
EVENT_FIELDS = COMMON_FIELDS + [
    "link_id", "chamber_id", "event_kind", "ceid", "lot_id", "wafer_id", "slot_no", "recipe_id",
]
EVENT_KINDS = [
    "LOT_START", "LOT_END", "WAFER_START", "WAFER_END",
    "CLEAN_START", "CLEAN_END", "PRECOAT_START", "PRECOAT_END",
]

# v0.2 선택 필드(required가 아님). 시뮬레이터는 v0.2 생산자라 이것까지 빠짐없이 낸다.
COMMON_OPTIONAL_FIELDS_V02 = ["received_ts_basis"]
TRACE_OPTIONAL_FIELDS_V02 = ["wafers_since_clean", "layer_no", "trace_id", "sample_no"]
HEARTBEAT_OPTIONAL_FIELDS_V02: list[str] = []
EVENT_OPTIONAL_FIELDS_V02 = ["wafers_since_clean"]

REQUIRED_FIELDS = {"trace": TRACE_FIELDS, "heartbeat": HEARTBEAT_FIELDS, "event": EVENT_FIELDS}
OPTIONAL_FIELDS_V02 = {
    "trace": TRACE_OPTIONAL_FIELDS_V02,
    "heartbeat": HEARTBEAT_OPTIONAL_FIELDS_V02,
    "event": EVENT_OPTIONAL_FIELDS_V02,
}
RECORD_TYPES = ("trace", "heartbeat", "event")


def producer_fields(record_type: str, version: str = "0.2") -> list[str]:
    """그 버전 생산자가 내는 필드 전체와 순서: 필수 → 종류별 선택 → 공통 선택.

    version="0.1"이면 필수만(trace·heartbeat). event는 v0.2부터 있다.
    """
    if version == "0.1":
        if record_type == "event":
            raise ValueError("event 레코드는 계약 v0.2부터 있다")
        return list(REQUIRED_FIELDS[record_type])
    if version != "0.2":
        raise ValueError(f"모르는 생산자 버전: {version}")
    return REQUIRED_FIELDS[record_type] + OPTIONAL_FIELDS_V02[record_type] + COMMON_OPTIONAL_FIELDS_V02


@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def contract_version() -> str:
    return str(load_schema()["x-contract-version"])


@lru_cache(maxsize=None)
def validator(definition: str | None = None) -> Draft202012Validator:
    """definition이 None이면 최상위(trace|heartbeat|event), 아니면 $defs/<definition>."""
    schema = dict(load_schema())
    if definition is not None:
        schema.pop("oneOf", None)
        schema["$ref"] = f"#/$defs/{definition}"
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def record_errors(record: dict[str, Any], definition: str | None = None) -> list[str]:
    errs = sorted(validator(definition).iter_errors(record), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in errs]


def find_duplicate_ids(ids: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    dups: list[str] = []
    for i in ids:
        if i in seen:
            dups.append(i)
        seen.add(i)
    return dups


# ---- 시각 ----
def ms_to_ts(ms: int) -> str:
    """에포크 ms → 계약 형식(UTC, 밀리초 3자리, Z)."""
    dt = datetime.fromtimestamp(ms // 1000, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03d}Z"


def ts_to_ms(ts: str) -> int:
    dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    return int(dt.timestamp()) * 1000 + dt.microsecond // 1000


def make_collect_id(equipment_id: str, collector_id: str, seq: int) -> str:
    return f"{equipment_id}:{collector_id}:{seq:012d}"
