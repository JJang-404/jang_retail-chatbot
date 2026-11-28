"""출력 쓰기 — JSONL(정본)·CSV(편의) + manifest.json. 파일: trace·heartbeat·events(v0.2)."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from . import __version__
from .contract import RECORD_TYPES, SOURCE_FIELDS, contract_version, ms_to_ts, producer_fields
from .generate import GENERATOR_NAME, SimResult

FILES = {"trace": "trace", "heartbeat": "heartbeat", "event": "events"}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _csv_columns(fields: list[str]) -> list[str]:
    cols: list[str] = []
    for f in fields:
        cols += [f"source_{s}" for s in SOURCE_FIELDS] if f == "source" else [f]
    return cols


def _csv_row(rec: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for k, v in rec.items():
        if k == "source":
            row.update({f"source_{s}": v[s] for s in SOURCE_FIELDS})
        elif v is None:
            row[k] = ""
        elif isinstance(v, bool):
            row[k] = "true" if v else "false"
        else:
            row[k] = v
    return row


def write_outputs(result: SimResult, out_dir: Path, formats: tuple[str, ...] = ("jsonl", "csv")) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = []
    for rtype in RECORD_TYPES:
        rows, fields = result.rows(rtype), producer_fields(rtype)
        if "jsonl" in formats:
            p = out_dir / f"{FILES[rtype]}.jsonl"
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
            outputs.append({"file": p.name, "record_type": rtype, "format": "jsonl", "rows": len(rows), "sha256": _sha256(p)})
        if "csv" in formats:
            p = out_dir / f"{FILES[rtype]}.csv"
            with open(p, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=_csv_columns(fields), lineterminator="\n")
                w.writeheader()
                for r in rows:
                    w.writerow(_csv_row(r))
            outputs.append({"file": p.name, "record_type": rtype, "format": "csv", "rows": len(rows), "sha256": _sha256(p)})
    manifest = {
        "schema_version": contract_version(),
        "generator": {"name": GENERATOR_NAME, "version": __version__},
        "is_simulated": True,
        "seed": result.config["seed"],
        "config_sha256": result.config_sha256,
        "config": result.config,
        "sim_start_ts": ms_to_ts(result.sim_start_ms),
        "sim_end_ts": ms_to_ts(result.sim_end_ms),
        "topology": result.topology,
        "outputs": outputs,
        "anomalies": result.anomalies,
    }
    mp = out_dir / "manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return mp
