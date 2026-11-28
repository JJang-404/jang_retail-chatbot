"""색인 정의 적용(로컬 임시 컨테이너·빈 클러스터용) — FMC W1-P4-03.

``app/platform/data/es-index-kb.json``(fmc-kb-v1, 별칭 fmc-kb)과 ``qdrant-kb.json``(fmc_kb_v1, 별칭 fmc-kb)을
_comment 키를 뺀 뒤 그대로 적용한다. 이미 있으면 건너뛴다(멱등). 적용 순서는 qdrant-kb.json _comment 의 (1)(2)(4).
서비스는 색인을 만들지 않는다(정의의 정본은 플랫폼 파일, 클러스터에서는 플랫폼 적재 단계가 만든다).

실행(서비스 폴더): uv run python scripts/create_indexes.py --es http://127.0.0.1:59200 --qdrant http://127.0.0.1:56333
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx

DATA = Path(__file__).resolve().parents[3] / "platform" / "data"


def load(name: str) -> dict:
    d = json.loads((DATA / name).read_text(encoding="utf-8"))
    d.pop("_comment", None)
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--es", required=True)
    ap.add_argument("--qdrant", required=True)
    a = ap.parse_args()
    es = load("es-index-kb.json")
    with httpx.Client(timeout=30) as c:
        if c.head(f"{a.es}/fmc-kb-v1").status_code == 404:
            r = c.put(f"{a.es}/fmc-kb-v1", json=es)
            print("ES PUT fmc-kb-v1", r.status_code, r.text[:200])
        else:
            print("ES fmc-kb-v1 이미 있음")
        q = load("qdrant-kb.json")
        name = q["collection_name"]
        if c.get(f"{a.qdrant}/collections/{name}").status_code == 404:
            print("Qdrant PUT", name, c.put(f"{a.qdrant}/collections/{name}", json=q["create"]).status_code)
            for idx in q["payload_indexes"]:
                c.put(f"{a.qdrant}/collections/{name}/index", params={"wait": "true"}, json=idx).raise_for_status()
            print("Qdrant alias", c.post(f"{a.qdrant}/collections/aliases", json=q["alias_actions"]).status_code)
        else:
            print(f"Qdrant {name} 이미 있음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
