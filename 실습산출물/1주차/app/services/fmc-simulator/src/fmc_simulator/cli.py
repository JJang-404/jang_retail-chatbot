"""fmc-sim — 설정 파일로 가상 설비 데이터를 만든다.

  uv run fmc-sim --config config/sample.yaml --out sample
  uv run fmc-sim --config config/sample.yaml --out /tmp/x --seed 7 --no-anomalies
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from .generate import simulate
from .writers import write_outputs


def load_config(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fmc-sim", description="FMC 가상 설비 데이터 시뮬레이터(계약 v0.2)")
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, help="설정의 seed를 덮어쓴다(manifest에도 반영)")
    ap.add_argument("--no-anomalies", action="store_true", help="이상 없이 정상 실행만")
    ap.add_argument("--format", default="jsonl", help="jsonl·csv 중 쉼표로(기본 jsonl만 — JSONL이 정본, CSV는 적재 편의용)")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    if a.seed is not None:
        cfg["seed"] = a.seed
    if a.no_anomalies:
        cfg["anomalies"] = []
    res = simulate(cfg)
    mp = write_outputs(res, a.out, tuple(x.strip() for x in a.format.split(",") if x.strip()))
    print(f"trace {len(res.trace)}행 · heartbeat {len(res.heartbeat)}행 · event {len(res.event)}행 · 이상 {len(res.anomalies)}건 → {mp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
