"""같은 시드 → 같은 결과(파일 바이트까지), 다른 시드 → 다른 값."""

from __future__ import annotations

import copy
import hashlib
import json

from fmc_simulator.generate import simulate
from fmc_simulator.writers import write_outputs


def _hashes(d):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir())}


def test_same_seed_same_bytes(config, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_outputs(simulate(config), a)
    write_outputs(simulate(copy.deepcopy(config)), b)
    ha, hb = _hashes(a), _hashes(b)
    assert set(ha) == {"trace.jsonl", "trace.csv", "heartbeat.jsonl", "heartbeat.csv",
                       "events.jsonl", "events.csv", "manifest.json"}
    assert ha == hb


def test_manifest_hashes_match_files(result, tmp_path):
    m = json.loads(write_outputs(result, tmp_path).read_text(encoding="utf-8"))
    files = _hashes(tmp_path)
    for o in m["outputs"]:
        assert files[o["file"]] == o["sha256"]
        assert o["rows"] == len(result.rows(o["record_type"]))
    assert m["seed"] == 42 and m["is_simulated"] is True


def test_different_seed_changes_values(config):
    cfg = copy.deepcopy(config)
    cfg["seed"] = 43
    a, b = simulate(config), simulate(cfg)
    assert [r["value"] for r in a.trace] != [r["value"] for r in b.trace]
