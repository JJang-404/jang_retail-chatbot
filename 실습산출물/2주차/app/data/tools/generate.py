"""설비 데이터 생성 — 시뮬레이터를 장애 주입 격자로 여러 번 돌려 raw 폴더와 manifest 를 만든다 (W2-P2-02 요청 1·4).

격자(W2-P1-02 R-S1-1): 경로 이상 5종 × 시드 4 + 값 이상 4종 × 시드 3 + 정상 4 = 36회.
  경로 5종 = 끊김 3(수집기·통신·장비 PC) + 지연 2(통신·수집기), 값 이상 4종 = drift·step_shift·gain_decay·mfc_drift.
  한 실행에 이상 1개만 넣는다(정답표가 곧 그 이상). 설비는 시드 순서에 따라 EQP-03·EQP-07 을 번갈아 쓰고,
  이상 시작 시각은 시드 순서로 조금씩 옮긴다(같은 시드 → 같은 바이트, 시각을 읽지 않음).
scale: small = 격자 1 시드(10회) · medium = 2 시드(18회) · large = 전체(36회). --lots = 기간(Lot 수, 1 Lot = 웨이퍼 25장).
시드 고정: 모든 시드는 이 파일의 SEEDS 표 하나. 같은 `--seed-base` 로 다시 돌리면 설비 데이터 해시가 같다.

시뮬레이터 코드는 고치지 않는다 — 그 CLI(fmc-sim · fmc-validate)를 그대로 부른다(R-9). 실행 위치는 --sim-dir.

실행(2주차 폴더에서)
  python3.12 -I app/data/tools/generate.py --scale small --out app/data/raw
  python3.12 -I app/data/tools/generate.py --scale large --out app/data/raw --defects
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
ROOT = APP.parent  # 2주차
SIM_FALLBACK = ROOT.parent / "1주차/app/services/fmc-simulator"  # app/services 복사 전에는 1주차 사본을 쓴다(읽기만)

# (kind, 설명, 이상 정의 만드는 함수 이름) — 정의는 build_anomaly 에 있다
PATH_KINDS = [("P1", "outage", "COL"), ("P2", "outage", "LINK"), ("P3", "outage", "EQP"), ("P4", "delay", "LINK"), ("P5", "delay", "COL")]
VALUE_KINDS = [("V1", "drift"), ("V2", "step_shift"), ("V3", "gain_decay"), ("V4", "mfc_drift")]
SEEDS = {"path": [101, 102, 103, 104], "value": [201, 202, 203], "normal": [301, 302, 303, 304]}
EQUIPMENT = ["EQP-03", "EQP-07"]
SCALE_SEEDS = {"small": 1, "medium": 2, "large": 4}


def build_anomaly(kind: str, typ: str, hop: str | None, eq: str, idx: int, lots: int) -> dict:
    """한 실행에 넣을 이상 1개. 시작 시각은 idx(시드 순서)로 20초씩 옮긴다."""
    shift = 20 * idx
    n = eq.split("-")[1]
    base = {"anomaly_id": "A01", "type": typ, "equipment_id": eq}
    if typ in ("outage", "delay"):
        hop_id = {"COL": "COL-01", "LINK": f"LINK-{n}", "EQP": eq}[hop]
        a = base | {"hop_id": hop_id, "start_s": 60 + shift, "duration_s": 60}
        if typ == "delay":
            a["delay_s"] = 15
        return a
    if typ == "drift":
        return base | {"svid": 1004, "start_s": 100 + shift, "duration_s": 150, "slope_per_s": 0.05}
    if typ == "step_shift":  # 샘플 A06 과 같은 모양 — 한 장만 벗어남. 웨이퍼 자리는 시드 순서로 바꾼다
        return base | {"svid": 1001, "wafer_id": f"LOT-{n}-0001-W{9 + idx:02d}", "step_ids": ["DEP"], "offset": -5.0}
    if typ == "gain_decay":
        return base | {"svid": 9701, "start_s": 100 + shift, "duration_s": 200, "decay_per_s": 0.003}
    if typ == "mfc_drift":
        return base | {"svid": 2001, "start_s": 100 + shift, "duration_s": 150, "slope_pct_per_s": 0.1}
    raise ValueError(typ)


def cells(scale: str) -> list[dict]:
    k = SCALE_SEEDS[scale]
    out = []
    for kid, typ, hop in PATH_KINDS:
        for i, seed in enumerate(SEEDS["path"][:k]):
            out.append({"cell": f"{kid}-s{seed}", "group": "path", "kind": kid, "type": typ, "hop": hop, "seed": seed, "idx": i})
    for kid, typ in VALUE_KINDS:
        for i, seed in enumerate(SEEDS["value"][: max(1, min(k, 3))]):
            out.append({"cell": f"{kid}-s{seed}", "group": "value", "kind": kid, "type": typ, "hop": None, "seed": seed, "idx": i})
    for i, seed in enumerate(SEEDS["normal"][:k]):
        out.append({"cell": f"N0-s{seed}", "group": "normal", "kind": "N0", "type": None, "hop": None, "seed": seed, "idx": i})
    for c in out:
        c["equipment_id"] = EQUIPMENT[c["idx"] % 2]
    return out


def sha256_path(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sim(sim_dir: Path, *args: str) -> subprocess.CompletedProcess:
    # --frozen: lock 파일을 바꾸지 않는다. --project: 시뮬레이터 폴더의 환경을 그대로 쓴다(읽기만).
    return subprocess.run(["uv", "run", "--frozen", "--project", str(sim_dir), *args], capture_output=True, text=True, cwd=str(sim_dir))


def run_cell(sim_dir: Path, cfg_base: dict, cell: dict, lots: int, out_root: Path, tmp: Path) -> dict:
    import yaml  # 이 스크립트는 pyyaml 이 있는 환경에서 실행(uv run --with pyyaml)

    cfg = json.loads(json.dumps(cfg_base))
    cfg["seed"] = cell["seed"]
    for e in cfg["equipment"]:
        e["lots"] = lots
    cfg["anomalies"] = [] if cell["group"] == "normal" else [build_anomaly(cell["kind"], cell["type"], cell["hop"], cell["equipment_id"], cell["idx"], lots)]
    cell_dir = out_root / "equipment" / cell["cell"]
    if cell_dir.exists():
        shutil.rmtree(cell_dir)
    cell_dir.mkdir(parents=True)
    cfg_path = tmp / f"{cell['cell']}.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = sim(sim_dir, "fmc-sim", "--config", str(cfg_path), "--out", str(cell_dir), "--format", "jsonl")
    if r.returncode != 0:
        raise RuntimeError(f"{cell['cell']} 생성 실패: {r.stderr[-300:]}")
    v = sim(sim_dir, "fmc-validate", str(cell_dir))
    files = {f.name: {"sha256": sha256_path(f), "bytes": f.stat().st_size} for f in sorted(cell_dir.glob("*.jsonl"))}
    mf = json.loads((cell_dir / "manifest.json").read_text(encoding="utf-8"))
    return {
        **{k: cell[k] for k in ("cell", "group", "kind", "type", "seed", "equipment_id")},
        "path": str(cell_dir.relative_to(out_root.parent)) if cell_dir.is_relative_to(out_root.parent) else str(cell_dir),
        "files": files,
        "config_sha256": hashlib.sha256(cfg_path.read_bytes()).hexdigest(),
        "anomalies": mf.get("anomalies", []),
        "validate": {"rc": v.returncode, "tail": v.stdout.strip().splitlines()[-1] if v.stdout.strip() else v.stderr.strip()[-200:]},
        "is_simulated": mf.get("is_simulated", True),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", choices=list(SCALE_SEEDS), default="small")
    ap.add_argument("--lots", type=int, default=1, help="기간 — 설비마다 Lot 수(1 Lot = 웨이퍼 25장)")
    ap.add_argument("--out", type=Path, default=APP / "data/raw")
    ap.add_argument("--sim-dir", type=Path, default=None)
    ap.add_argument("--defects", action="store_true", help="시험 전용 결함 폴더(재전송 2%%·null 1%%·계약 위반)도 만든다")
    ap.add_argument("--as-of", default="2026-11-28", help="manifest 에 적는 생성 표기(시계를 읽지 않는다 — 재현성)")
    a = ap.parse_args()

    sim_dir = a.sim_dir or (APP / "services/fmc-simulator" if (APP / "services/fmc-simulator").exists() else SIM_FALLBACK)
    if not (sim_dir / "config/sample.yaml").exists():
        print(f"시뮬레이터 폴더 없음: {sim_dir}", file=sys.stderr)
        return 2
    import yaml

    cfg_base = yaml.safe_load((sim_dir / "config/sample.yaml").read_text(encoding="utf-8"))
    # 절대 경로로 고정한다 — fmc-sim 서브프로세스는 cwd=sim_dir 로 돌기 때문에,
    # --out 을 상대 경로로 주면 시뮬레이터 폴더 밑에 잘못 쓰인다(실측으로 확인한 결함).
    out_root = a.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    runs = []
    with tempfile.TemporaryDirectory() as td:
        for c in cells(a.scale):
            print("생성", c["cell"], flush=True)
            runs.append(run_cell(sim_dir, cfg_base, c, a.lots, out_root, Path(td)))
    bad = [r for r in runs if r["validate"]["rc"] != 0]

    manifest_path = out_root / "manifest.json"
    prev = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest = {
        **{k: v for k, v in prev.items() if k not in ("equipment",)},
        "schema": "fmc-raw-manifest/1",
        "is_simulated": True,
        "as_of": a.as_of,
        "equipment": {
            "scale": a.scale, "lots": a.lots, "simulator": str(sim_dir.relative_to(ROOT.parent)) if sim_dir.is_relative_to(ROOT.parent) else str(sim_dir),
            "simulator_contract": "v0.2", "seeds": SEEDS,
            "runs": len(runs), "run_counts": {g: sum(r["group"] == g for r in runs) for g in ("path", "value", "normal")},
            "rows": {n: sum(_lines(out_root.parent / r["path"] / n) for r in runs) for n in ("trace.jsonl", "heartbeat.jsonl", "events.jsonl")},
            "anomalies_total": sum(len(r["anomalies"]) for r in runs),
            "validate_violations": len(bad),
            "runs_detail": runs,
        },
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(json.dumps({k: manifest["equipment"][k] for k in ("scale", "runs", "run_counts", "rows", "anomalies_total", "validate_violations")}, ensure_ascii=False))
    if a.defects:
        from defects import make_defects  # 같은 폴더 모듈

        make_defects(out_root, runs, sim_dir)
    return 1 if bad else 0


def _lines(p: Path) -> int:
    if not p.exists():
        return 0
    with open(p, "rb") as f:
        return sum(1 for _ in f)


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    raise SystemExit(main())
