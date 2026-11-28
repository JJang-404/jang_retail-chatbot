"""RRF(Reciprocal Rank Fusion) 결합 (ADR-002). 출처(J-6): 리테일 retrieval_service/fusion.py 그대로 복사(변경 없음).

score_rrf(d) = Σ_{리스트 L에 d가 있음} 1 / (k_rrf + rank_L(d)),  rank 는 1부터, k_rrf 기본 60.

BM25 점수와 코사인 점수는 단위가 달라 직접 더할 수 없으므로 **순위만** 쓴다. 한쪽 리스트에만 있는
청크는 그 리스트의 항만 더한다. 동점은 (더 많은 리스트에 등장 → 더 좋은 최고 순위 → chunk_id) 순으로 깬다.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Fused:
    chunk_id: str
    score_rrf: float
    ranks: dict[str, int] = field(default_factory=dict)  # 리스트 이름 → 1부터 시작하는 순위


def rrf_fuse(ranked_lists: dict[str, list[str]], k_rrf: int = 60, top_k: int | None = None) -> list[Fused]:
    """여러 순위 리스트(chunk_id 목록, 앞이 1위)를 RRF 로 결합해 점수 내림차순으로 돌려준다.

    >>> [f.chunk_id for f in rrf_fuse({"bm25": ["a", "b"], "vector": ["b", "c"]})]
    ['b', 'a', 'c']
    """
    if k_rrf < 0:
        raise ValueError("k_rrf 는 0 이상")
    acc: dict[str, Fused] = {}
    for name, ids in ranked_lists.items():
        seen: set[str] = set()
        rank = 0
        for cid in ids:
            if cid in seen:  # 같은 리스트 안 중복은 첫 순위만 인정
                continue
            seen.add(cid)
            rank += 1
            f = acc.setdefault(cid, Fused(chunk_id=cid, score_rrf=0.0))
            f.score_rrf += 1.0 / (k_rrf + rank)
            f.ranks[name] = rank
    fused = sorted(
        acc.values(),
        key=lambda f: (-f.score_rrf, -len(f.ranks), min(f.ranks.values()), f.chunk_id),
    )
    return fused[:top_k] if top_k is not None else fused
