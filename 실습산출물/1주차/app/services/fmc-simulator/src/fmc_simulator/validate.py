"""fmc-validate — 계약 게이트. 폴더(또는 파일)의 *.jsonl·manifest.json을 schema.yaml로 검사한다.

시뮬레이터 출력뿐 아니라 실데이터 변환기 출력도 같은 명령으로 검사한다.
계약 0.x 레코드는 모두 통과 대상이다(추가만 규칙) — v0.2 검사기로 v0.1 출력도 검사한다.
실패가 하나라도 있으면 종료 코드 1(다음 단계로 넘기지 않는다).

  uv run fmc-validate sample
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .contract import contract_version, find_duplicate_ids, record_errors

MAX_SHOW = 20


def validate_paths_detail(paths: list[Path]) -> tuple[int, list[str], dict[str, int]]:
    """(검사한 건수, 문제 목록, 레코드 schema_version별 건수)."""
    files: list[Path] = []
    for p in paths:
        files += sorted(p.glob("*.jsonl")) + sorted(p.glob("manifest.json")) if p.is_dir() else [p]
    problems: list[str] = []
    ids: list[str] = []
    n = 0
    versions: dict[str, int] = {}
    for f in files:
        if f.name == "manifest.json":
            n += 1
            problems += [f"{f.name}: {e}" for e in record_errors(json.loads(f.read_text(encoding="utf-8")), "manifest")]
            continue
        with open(f, encoding="utf-8") as fh:
            for ln, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                n += 1
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as e:
                    problems.append(f"{f.name}:{ln}: JSON 아님 — {e}")
                    continue
                problems += [f"{f.name}:{ln}: {e}" for e in record_errors(rec)]
                if isinstance(rec, dict):
                    v = str(rec.get("schema_version"))
                    versions[v] = versions.get(v, 0) + 1
                if isinstance(rec, dict) and "collect_id" in rec:
                    ids.append(rec["collect_id"])
    dups = find_duplicate_ids(ids)
    problems += [f"collect_id 중복: {d}" for d in dups[:MAX_SHOW]]
    return n, problems, versions


def validate_paths(paths: list[Path]) -> tuple[int, list[str]]:
    """(검사한 건수, 문제 목록) — 다른 서비스가 import하는 형태(v0.1부터 그대로)."""
    n, problems, _ = validate_paths_detail(paths)
    return n, problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fmc-validate", description="FMC 데이터 계약 검사")
    ap.add_argument("paths", nargs="+", type=Path)
    a = ap.parse_args(argv)
    n, problems, vs = validate_paths_detail(a.paths)
    if problems:
        for p in problems[:MAX_SHOW]:
            print("FAIL", p)
        print(f"계약 v{contract_version()} 검사 실패: {len(problems)}건 / {n}건")
        return 1
    by_ver = ", ".join(f"v{k} {vs[k]}건" for k in sorted(vs))
    print(f"계약 v{contract_version()} 검사 통과: {n}건, collect_id 중복 0" + (f" (레코드 버전: {by_ver})" if by_ver else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
