"""수집 건 ID — 중복 0, (수집기, 설비)마다 1부터 빈 번호 없이. trace·heartbeat·event가 한 번호 줄을 쓴다."""

from __future__ import annotations

from conftest import all_rows
from fmc_simulator.contract import find_duplicate_ids


def test_collect_id_no_duplicates(result):
    ids = [r["collect_id"] for r in all_rows(result)]
    assert find_duplicate_ids(ids) == []


def test_collect_id_is_equipment_collector_seq(result):
    for r in all_rows(result):
        eq, col, seq = r["collect_id"].split(":")
        assert (eq, col, int(seq)) == (r["equipment_id"], r["collector_id"], r["collector_seq"])


def test_collector_seq_contiguous_in_arrival_order(result):
    rows = all_rows(result)
    for eq in {r["equipment_id"] for r in rows}:
        mine = sorted((r for r in rows if r["equipment_id"] == eq), key=lambda r: r["collector_seq"])
        assert [r["collector_seq"] for r in mine] == list(range(1, len(mine) + 1))
        recv = [r["received_ts"] for r in mine]
        assert recv == sorted(recv), "일련번호는 수신 순서"


def test_baseline_also_unique(baseline):
    assert find_duplicate_ids(r["collect_id"] for r in all_rows(baseline)) == []


def test_one_sequence_spans_all_record_types(result):
    """설비마다 번호 줄이 하나 — 세 파일을 합쳐야 빈칸이 없고, 각 종류가 그 줄에 섞여 있다."""
    for eq in {r["equipment_id"] for r in result.trace}:
        kinds = {r["record_type"] for r in all_rows(result) if r["equipment_id"] == eq}
        assert kinds == {"trace", "heartbeat", "event"}
