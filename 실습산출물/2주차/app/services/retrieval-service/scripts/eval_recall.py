"""실연동 검색 평가 — 실행 중인 retrieval-service 에 HTTP 로 붙어 Recall@5 기준선을 잰다 (FMC W1-P4-03).

출처(J-6): 리테일 scripts/eval_live.py 의 "서비스에 붙어 표로 출력" 방식만 따르고 내용은 새로 썼다(그래프·리테일 질의 삭제).

입력: ``app/tests/eval/protocol_q20.json`` (20문항, 코퍼스에서만 만든 질문·정답 청크)
지표
- Recall@5 = 문항별 |gold_chunk_ids ∩ top5| / |gold_chunk_ids| 의 평균
- Hit@5    = gold 청크가 하나라도 top5 에 있는 문항 비율
- DocHit@5 = gold 문서가 하나라도 top5 에 있는 문항 비율
- 질의에 메시지 번호가 있는 문항의 msg_in_top5 비율, top_score(최고 코사인) 분포

실행(서비스 폴더): uv run python scripts/eval_recall.py --base http://localhost:8001 [--ingest] [--out result.json]
종료 코드는 항상 0(기준선 측정 — 목표 0.8은 가정이라 판정하지 않는다). 요청 실패만 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

EVAL = Path(__file__).resolve().parents[3] / "tests" / "eval" / "protocol_q20.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8001")
    ap.add_argument("--eval", default=str(EVAL))
    ap.add_argument("--ingest", action="store_true", help="평가 전에 /ingest/seed 를 2회 실행해 멱등을 확인")
    ap.add_argument("--out", default=None, help="문항별 결과 JSON 저장 경로")
    a = ap.parse_args()
    data = json.loads(Path(a.eval).read_text(encoding="utf-8"))
    k = int(data.get("k", 5))
    rows, out = [], {"items": []}
    with httpx.Client(base_url=a.base, timeout=120) as c:
        health = c.get("/healthz").json()
        print("healthz:", json.dumps(health, ensure_ascii=False))
        if a.ingest:
            r1 = c.post("/ingest/seed").json()
            r2 = c.post("/ingest/seed").json()
            idem = (r1["elasticsearch"]["count"], r1["qdrant"]["count"]) == (r2["elasticsearch"]["count"], r2["qdrant"]["count"])
            print(f"ingest#1 chunks={r1['chunks']} es={r1['elasticsearch']} qdrant={r1['qdrant']} rejected={r1['rejected_docs']}")
            print(f"ingest#2 es={r2['elasticsearch']} qdrant={r2['qdrant']} → 멱등 {'PASS' if idem else 'FAIL'}")
            out["ingest"] = {"first": r1, "second": r2, "idempotent": idem}
        recalls, hits, dochits, msg_flags, tops = [], [], [], [], []
        for it in data["items"]:
            r = c.post("/search/hybrid", json={"query": it["query"], "top_k": k})
            if r.status_code != 200:
                print(f"{it['id']}: HTTP {r.status_code} {r.text[:200]}", file=sys.stderr)
                return 1
            body = r.json()
            top_ids = [h["chunk_id"] for h in body["hits"][:k]]
            top_docs = [h["doc_id"] for h in body["hits"][:k]]
            gold = it["gold_chunk_ids"]
            rec = len(set(gold) & set(top_ids)) / len(gold)
            hit = rec > 0
            dhit = bool(set(it["gold_doc_ids"]) & set(top_docs))
            recalls.append(rec)
            hits.append(hit)
            dochits.append(dhit)
            tops.append(body["top_score"])
            if body["query_message_ids"]:
                msg_flags.append(bool(body["msg_in_top5"]))
            gold_rank = next((i + 1 for i, cid in enumerate(top_ids) if cid in gold), None)
            rows.append([it["id"], it["query"], ",".join(body["query_message_ids"]) or "-", f"{rec:.2f}",
                         gold_rank or "-", body["top_score"], body["msg_in_top5"], top_ids[0] if top_ids else "-"])
            out["items"].append({"id": it["id"], "query": it["query"], "gold": gold, "top5": top_ids, "recall": rec,
                                 "gold_rank": gold_rank, "top_score": body["top_score"],
                                 "query_message_ids": body["query_message_ids"], "msg_in_top5": body["msg_in_top5"]})
    n = len(recalls)
    summary = {
        "n": n,
        "recall_at_5": round(sum(recalls) / n, 4),
        "hit_at_5": round(sum(hits) / n, 4),
        "doc_hit_at_5": round(sum(dochits) / n, 4),
        "msg_in_top5_rate": round(sum(msg_flags) / len(msg_flags), 4) if msg_flags else None,
        "msg_queries": len(msg_flags),
        "top_score_min": min(tops),
        "top_score_max": max(tops),
        "top_score_lt_0.6": sum(1 for t in tops if t < 0.6),
    }
    out["summary"] = summary
    print()
    print("| ID | 질의 | 질의 번호 | recall | 정답 순위 | top_score | msg_in_top5 | 1위 청크 |")
    print("|---|---|---|---|---|---|---|---|")
    for row in rows:
        print("| " + " | ".join(str(x) for x in row) + " |")
    print()
    print("summary:", json.dumps(summary, ensure_ascii=False))
    if a.out:
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
