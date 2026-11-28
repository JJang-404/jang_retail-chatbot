"""검색·적재 흐름 (엔드포인트와 저장소 사이의 업무 로직).

출처(J-6): 리테일 ``retrieval_service/service.py`` 의 hybrid_search·ingest_seed 흐름을 복사한 뒤 수정 — 그래프 검색·
그래프 적재 삭제, 메시지 번호 추출·필터·가중, 출처 3항목 거절, 근거 게이트 지원 필드 추가.

Hybrid 검색 단계 (``hybrid_search``)
1. 질의 메시지 번호 추출: ``msgid.extract_msg_ids("S6F11이 뭐예요?") == ["S6F11"]``.
2. 질의 임베딩: AI Gateway ``embed``(bge-m3, 1024차원) — 문서 임베딩과 같은 모델.
3. 후보 수집(같은 필터를 양쪽에): ES BM25 상위 N(nori + body.std, 질의 번호가 있으면 msg_id term 가중) +
   Qdrant 코사인 상위 N + (질의 번호가 있으면) 그 번호를 가진 청크 목록 'msg'.
   요청 ``filters.msg_ids`` 는 **필터**(그 번호를 가진 청크만), 질의에서 뽑은 번호는 **가중**(BM25 boost + RRF 세 번째 목록).
4. RRF 결합: score = Σ 1/(60 + rank) → 상위 k(기본 5).
5. 점수 보충: 한쪽 목록에만 있던 hit 의 코사인·BM25 를 id 필터로 다시 조회(보고용, 순위는 바꾸지 않음).
6. snippet: 질문·메시지 번호와 관련된 문장(청크 첫 부분 무조건 복사 금지).
7. 게이트 지원 필드: top 코사인, 질의 번호가 상위 5개에 있는지(``gate.decide``).

텍스트는 모두 **데이터**로만 돌려준다(FMC-F006-AC3). LLM 을 부르지 않는다.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from . import gate as gate_mod
from .backends import Embedder, Filters, Lexical, UpstreamError, Vector
from .chunking import build_chunks, chunk_point_id, load_seed
from .config import Settings
from .fusion import rrf_fuse
from .msgid import extract_msg_ids, normalize_list
from .snippet import extract_snippet

log = logging.getLogger("retrieval.service")

# 계약 doc_type(protocol·guide) ↔ 색인 저장값(시드 doc_type, 예 protocol_public)
API_DOC_TYPES = ("protocol", "guide")


def api_doc_type(stored: str) -> str:
    for t in API_DOC_TYPES:
        if stored == t or stored.startswith(t + "_"):
            return t
    return stored


def stored_doc_types(api_types: list[str] | None) -> list[str]:
    out: list[str] = []
    for t in api_types or []:
        out += [t, f"{t}_public"]
    return out


class BadInput(Exception):
    pass


@dataclass
class Backends:
    embedder: Embedder
    lexical: Lexical
    vector: Vector


def _meta(src: dict) -> dict:
    return {
        "doc_id": src["doc_id"],
        "title": src["title"],
        "doc_type": api_doc_type(src.get("doc_type", "")),
        "section": src.get("section"),
        "text": src.get("body", ""),
        "message_ids": list(src.get("msg_id") or []),
        "source_url": src.get("source_url", ""),
        "accessed_on": str(src.get("accessed_at", ""))[:10],
        "license": src.get("license", ""),
        "redistribution": src.get("redistribution"),
    }


def hybrid_search(b: Backends, s: Settings, query: str, k: int = 5, doc_types: list[str] | None = None,
                  msg_ids: list[str] | None = None, doc_ids: list[str] | None = None) -> dict:
    n = max(s.candidate_n, k)
    qids = extract_msg_ids(query)
    flt = Filters(doc_types=stored_doc_types(doc_types), msg_ids=normalize_list(msg_ids), doc_ids=list(doc_ids or []))
    boost_ids = [m for m in qids if not flt.msg_ids or m in flt.msg_ids]
    # 1) 질의 임베딩
    qvec = b.embedder.embed([query])[0]
    # 2) 후보 수집
    bm25, bm25_matched = b.lexical.search(query, size=n, flt=flt, query_msg_ids=boost_ids)
    vec = b.vector.search(qvec, limit=n, flt=flt)
    msg = b.lexical.search_by_msg(query, boost_ids, size=n, flt=flt) if boost_ids else []
    bm25_score = {cid: sc for cid, sc, _ in bm25}
    cos_score = {cid: sc for cid, sc, _ in vec}
    meta: dict[str, dict] = {}
    for cid, _, src in bm25 + msg + vec:
        meta.setdefault(cid, _meta(src))
    # 3) RRF
    lists = {"bm25": [c for c, _, _ in bm25], "vector": [c for c, _, _ in vec]}
    if msg:
        lists["msg"] = [c for c, _, _ in msg]
    fused = rrf_fuse(lists, k_rrf=s.rrf_k, top_k=k)
    # 4) 점수 보충(보고용)
    miss_cos = [f.chunk_id for f in fused if f.chunk_id not in cos_score]
    if miss_cos:
        for cid, sc, _ in b.vector.search(qvec, limit=len(miss_cos), only_point_ids=[chunk_point_id(c) for c in miss_cos]):
            cos_score[cid] = sc
    miss_bm = [f.chunk_id for f in fused if f.chunk_id not in bm25_score]
    if miss_bm:
        for cid, sc, _ in b.lexical.search(query, size=len(miss_bm), query_msg_ids=boost_ids, only_ids=miss_bm)[0]:
            bm25_score[cid] = sc
    # 5) hit 구성 + snippet
    hits = []
    for rank, f in enumerate(fused, start=1):
        m = meta[f.chunk_id]
        hits.append(
            {
                "chunk_id": f.chunk_id,
                **m,
                "msg_id": m["message_ids"],  # 프롬프트 필드 이름(계약 message_ids 와 같은 값)
                "snippet": extract_snippet(query, m["text"], msg_ids=qids),
                "rank": rank,
                "score": round(f.score_rrf, 6),
                "score_bm25": round(bm25_score[f.chunk_id], 4) if f.chunk_id in bm25_score else None,
                "score_vector": round(cos_score[f.chunk_id], 4) if f.chunk_id in cos_score else None,
                "score_rrf": round(f.score_rrf, 6),
                "ranks": f.ranks,
            }
        )
    # 6) 게이트 지원 필드
    top_cos = max((h["score_vector"] for h in hits if h["score_vector"] is not None), default=None)
    g = gate_mod.decide(top_cos, s.threshold, qids, [h["message_ids"] for h in hits])
    return {
        "hits": hits,
        "top_score": round(g.top_score, 4),
        "threshold": g.threshold,
        "threshold_passed": g.passed,
        "query_message_ids": qids,
        "msg_in_top5": g.msg_in_top5,
        "gate": g.as_dict(),
        "candidates": {"bm25": len(bm25), "vector": len(vec), "msg": len(msg), "bm25_matched": bm25_matched},
    }


def ingest_seed(b: Backends, s: Settings) -> dict:
    """시드 → 메시지 단위 청크 → 임베딩(배치) → ES·Qdrant 색인. 재실행해도 개수 불변(멱등)."""
    t0 = time.monotonic()
    records = load_seed(s.seed_dir, s.seed_file)
    chunks, rejected = build_chunks(records, s.chunk_max_chars)
    if not chunks:
        raise BadInput("적재할 청크가 없습니다(시드가 비었거나 모두 출처 3항목 결측)")
    by_type: dict[str, int] = {}
    for c in chunks:
        t = api_doc_type(c.doc_type)
        by_type[t] = by_type.get(t, 0) + 1
    vectors = b.embedder.embed([c.embed_text for c in chunks])
    es = b.lexical.index_chunks(chunks)
    qd = b.vector.upsert_chunks(chunks, vectors)
    if es["count"] != len(chunks) or qd["count"] != len(chunks):
        raise UpstreamError("ingest", f"count mismatch chunks={len(chunks)} es={es['count']} qdrant={qd['count']}")
    return {
        "chunks": {"total": len(chunks), "by_doc_type": by_type,
                   "with_msg_id": sum(1 for c in chunks if c.msg_id)},
        "rejected_docs": rejected,
        "elasticsearch": es,
        "qdrant": qd,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
    }
