"""의도적 결함 주입 — 시험 전용 폴더에만 쓴다(운영 raw 폴더에 섞지 않음, W2-P1-02 §3 수치 그대로).

- 재전송 중복 collect_id: 2%(제안) — 유일성 ② 경고(무시·건수 보고)
- trace 값 null: 1%(제안) — 완전성 ③ 경고
- 계약 위반 레코드: generate.py 가 만든 cell 중 하나에서 레코드를 하나 복제해 `event_ts` 를 지워 계약 위반으로 만든다(유효성 차단)

출력: app/data/raw/test_defects/{retransmit_2pct.jsonl, null_1pct.jsonl, contract_violation.jsonl, report.json}
"""

from __future__ import annotations

import json
from pathlib import Path


def make_defects(out_root: Path, runs: list[dict], sim_dir: Path) -> None:
    td = out_root / "test_defects"
    td.mkdir(exist_ok=True)
    src_cell = next((r for r in runs if r["group"] == "normal"), runs[0])
    trace_path = out_root.parent / src_cell["path"] / "trace.jsonl"
    lines = trace_path.read_text(encoding="utf-8").splitlines() if trace_path.exists() else []
    n = len(lines)
    report = {"source_cell": src_cell["cell"], "source_rows": n}

    # 재전송 2%: 같은 collect_id 레코드를 그대로 한 번 더(Bronze 쪽에서 무시해야 하는 중복)
    k = max(1, round(n * 0.02))
    (td / "retransmit_2pct.jsonl").write_text("\n".join(lines[:k] * 2), encoding="utf-8")
    report["retransmit_rows"] = k

    # null 1%: outputs 값을 null 로 바꾼 레코드(완전성 경고 — 행은 유지, 결측 보고 대상)
    import random

    rng = random.Random(42)
    idx = sorted(rng.sample(range(n), max(1, round(n * 0.01)))) if n else []
    nulled = []
    for i in idx:
        try:
            rec = json.loads(lines[i])
            for v in rec.get("outputs", {}).values():
                if isinstance(v, dict) and "value" in v:
                    v["value"] = None
            nulled.append(json.dumps(rec, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            continue
    (td / "null_1pct.jsonl").write_text("\n".join(nulled), encoding="utf-8")
    report["null_rows"] = len(nulled)

    # 계약 위반 1건: event_ts 필드 제거(필수 필드 결측 → fmc-validate 가 반드시 잡아야 함)
    bad = []
    if lines:
        rec = json.loads(lines[0])
        rec.pop("event_ts", None)
        bad.append(json.dumps(rec, ensure_ascii=False))
    (td / "contract_violation.jsonl").write_text("\n".join(bad), encoding="utf-8")
    report["contract_violation_rows"] = len(bad)

    (td / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("의도적 결함:", report)
