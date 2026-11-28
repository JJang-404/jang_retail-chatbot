"""계약 검사 — 출력이 schema.yaml을 통과하고, 생산자는 정의된 필드만 내며, 게이트가 나쁜 레코드를 막는다.

v0.2: 추가만 규칙이라 v0.1 레코드(선택 필드 없음, schema_version "0.1")도 그대로 통과해야 한다.
"""

from __future__ import annotations

import copy
import json

from conftest import all_rows
from fmc_simulator.contract import (
    COMMON_OPTIONAL_FIELDS_V02,
    EVENT_FIELDS,
    EVENT_KINDS,
    HEARTBEAT_FIELDS,
    TRACE_FIELDS,
    TRACE_OPTIONAL_FIELDS_V02,
    contract_version,
    load_schema,
    producer_fields,
    record_errors,
    ts_to_ms,
    validator,
)
from fmc_simulator.validate import main as validate_main
from fmc_simulator.writers import write_outputs


def _required(defn: str) -> set[str]:
    d = load_schema()["$defs"]
    return set(d["common_fields"]["required"]) | set(d[defn]["required"])


def _declared(defn: str) -> set[str]:
    d = load_schema()["$defs"]
    return set(d["common_fields"]["properties"]) | set(d[defn]["properties"])


def test_schema_is_valid_and_version_is_0_2():
    for defn in (None, "trace_record", "heartbeat_record", "event_record", "manifest"):
        validator(defn)  # check_schema 포함
    assert contract_version() == "0.2"


def test_every_record_passes_schema(result):
    rows = all_rows(result)
    assert result.event, "v0.2 생산자는 event를 낸다"
    for r in rows:
        assert record_errors(r) == [], r


def test_manifest_passes_schema(result, tmp_path):
    mp = write_outputs(result, tmp_path)
    m = json.loads(mp.read_text(encoding="utf-8"))
    assert record_errors(m, "manifest") == []
    assert {o["record_type"] for o in m["outputs"]} == {"trace", "heartbeat", "event"}


def test_required_lists_unchanged_for_v01_importers():
    """다른 서비스가 import하는 필수 필드 목록은 v0.1 그대로(추가만 규칙 — 필수로 올린 필드 없음)."""
    assert set(TRACE_FIELDS) == _required("trace_record")
    assert set(HEARTBEAT_FIELDS) == _required("heartbeat_record")
    assert set(EVENT_FIELDS) == _required("event_record")
    assert len(TRACE_FIELDS) == 23 and len(HEARTBEAT_FIELDS) == 15
    assert producer_fields("trace", "0.1") == TRACE_FIELDS
    # v0.2 선택 필드는 스키마에 선언돼 있고 required가 아니다
    for f in TRACE_OPTIONAL_FIELDS_V02 + COMMON_OPTIONAL_FIELDS_V02:
        assert f in _declared("trace_record") and f not in _required("trace_record")


def test_producer_emits_exactly_contract_fields(result):
    """생산자 엄격: v0.2 생산자는 필수 + v0.2 선택 필드를 빠짐없이, 그 밖의 필드는 내지 않는다(순서까지)."""
    assert all(list(r) == producer_fields("trace") for r in result.trace)
    assert all(list(r) == producer_fields("heartbeat") for r in result.heartbeat)
    assert all(list(r) == producer_fields("event") for r in result.event)
    assert all(r["received_ts_basis"] == "collector" for r in all_rows(result))
    assert all(r["layer_no"] is None for r in result.trace)


def test_all_rows_simulated_and_versioned(result):
    rows = all_rows(result)
    assert rows and all(r["is_simulated"] is True for r in rows)
    assert all(r["schema_version"] == "0.2" and r["source"]["kind"] == "simulator" for r in rows)


def test_sent_not_before_event_same_clock(result):
    assert all(ts_to_ms(r["sent_ts"]) >= ts_to_ms(r["event_ts"]) for r in all_rows(result))


def test_lot_wafer_recipe_step_hierarchy(result, config):
    steps = [s["step_id"] for s in config["recipes"]["RCP-SIN-A"]["steps"]]
    clean_steps = [s["step_id"] for s in config["recipes"]["RCP-CLEAN"]["steps"]]
    for eq in config["equipment"]:
        rows = [r for r in result.trace if r["equipment_id"] == eq["id"]]
        proc = [r for r in rows if r["recipe_id"] == eq["recipe_id"]]
        lots = {r["lot_id"] for r in proc}
        assert len(lots) == eq["lots"]
        for lot in lots:
            slots = {r["slot_no"] for r in proc if r["lot_id"] == lot}
            # 끊김으로 빠진 웨이퍼가 있어도 자리 번호는 1~25 안. 샘플은 60초 끊김 2번(EQP-03)이 웨이퍼 약 8장을 지운다
            # (v0.2는 웨이퍼당 15초 — v0.1 18초보다 짧아 v0.1의 '20장 이상'은 15장 이상으로 낮춤)
            assert slots <= set(range(1, 26)) and len(slots) >= 15
        assert {r["step_id"] for r in proc} == set(steps)
        assert all(r["step_no"] == steps.index(r["step_id"]) + 1 for r in proc)
        assert all(r["wafer_id"] == f"{r['lot_id']}-W{r['slot_no']:02d}" for r in proc)
        # 세정 행: 웨이퍼 맥락 없음, 레시피·단계는 세정 것
        clean = [r for r in rows if r["recipe_id"] == "RCP-CLEAN"]
        assert clean and len(clean) + len(proc) == len(rows)
        assert all(r["lot_id"] is None and r["wafer_id"] is None and r["slot_no"] is None for r in clean)
        assert all(r["step_no"] == clean_steps.index(r["step_id"]) + 1 for r in clean)


def test_consumer_tolerates_unknown_field(result):
    """추가만 규칙: 다음 버전에서 필드가 늘어도 지금 검사기는 통과시킨다."""
    for r0 in (result.trace[0], result.event[0]):
        r = copy.deepcopy(r0)
        r["schema_version"] = "0.3"
        r["future_field"] = "x"
        assert record_errors(r) == []


def test_v01_records_still_validate(result):
    """v0.1 생산자(선택 필드 없음)의 레코드는 v0.2 검사기를 그대로 통과한다."""
    for r0 in result.trace[:50] + result.heartbeat[:50]:
        req = TRACE_FIELDS if r0["record_type"] == "trace" else HEARTBEAT_FIELDS
        r = {k: r0[k] for k in req}
        r["schema_version"] = "0.1"
        assert record_errors(r) == [], r
    # 변환기가 수신 시각을 복사한 경우도 표시할 수 있다
    assert record_errors({**result.trace[0], "received_ts_basis": "copied"}) == []


def test_gate_rejects_broken_records(result):
    ok = result.trace[0]
    ev = result.event[0]
    bad_cases = [
        {k: v for k, v in ok.items() if k != "received_ts"},           # 수신 시각 없음
        {**ok, "received_ts": "2026-01-05 00:00:01"},                    # 형식 틀림(UTC·ms·Z 아님)
        {**ok, "collect_id": "EQP-03-1"},                                # 수집 건 ID 형식 틀림
        {**ok, "schema_version": "1.0"},                                 # 깨는 변경 버전
        {**ok, "record_type": "heartbeat"},                              # 종류와 필드 불일치
        {**ok, "is_simulated": "true"},                                  # 타입 틀림
        {**ok, "received_ts_basis": "guess"},                            # v0.2 enum 밖
        {**ok, "wafers_since_clean": -1},                                # v0.2 범위 밖
        {**ok, "sample_no": 0},                                          # SMPLN은 1부터
        {**ev, "event_kind": "COFFEE_BREAK"},                            # 이벤트 종류 enum 밖
        {k: v for k, v in ev.items() if k != "ceid"},                    # 이벤트 필수 필드 없음
        {**ev, "record_type": "trace"},                                  # 종류와 필드 불일치
    ]
    for b in bad_cases:
        assert record_errors(b) != [], b
    assert set(EVENT_KINDS) == set(load_schema()["$defs"]["event_record"]["properties"]["event_kind"]["enum"])


def test_validate_cli_exit_codes(result, tmp_path):
    write_outputs(result, tmp_path, ("jsonl",))
    assert validate_main([str(tmp_path)]) == 0
    # 같은 수집 건을 한 번 더 넣으면(재시도 중복) 게이트가 실패해야 한다 — trace·event 사이도 같은 ID 공간
    with open(tmp_path / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({**result.event[0], "collect_id": result.trace[0]["collect_id"]}, ensure_ascii=False) + "\n")
    assert validate_main([str(tmp_path)]) == 1
