"""외부 저장소·임베딩 클라이언트 래퍼.

출처(J-6): 리테일 ``retrieval_service/backends.py`` 를 복사한 뒤 수정 — 그래프 DB 클라이언트·어휘 게이트용 analyze 삭제,
필터를 FMC 필드(doc_type·msg_id·doc_id·license)로 교체, BM25 질의에 ``body.std``(표준 분석기) 필드와 메시지 번호
``msg_id`` term 가중을 더함, 메시지 번호 후보 목록(``search_by_msg``) 추가.

쓰는 API(R-4) — 리테일 W1-P4-03 에서 공식 문서로 확인한 것과 같은 호출만 쓴다(확인 URL은 리테일 README §확인한 문서):
- elasticsearch-py 9.x: ``Elasticsearch(hosts, request_timeout=)``, ``search(index=, query=, size=, track_total_hits=)``,
  ``count(index=)``, ``delete_by_query(index=, query=, refresh=, conflicts=)``, ``indices.refresh``, ``ping``,
  ``helpers.bulk(client, actions, raise_on_error=False)``.
  질의 DSL: ``bool``(must·should·filter·minimum_should_match), ``multi_match``(best_fields), ``term``·``terms``(boost), ``ids``.
- qdrant-client 1.20: ``query_points(collection_name, query, query_filter, limit, with_payload)``, ``upsert``, ``count``,
  ``delete(points_selector=FilterSelector)``, ``get_collection``, ``FieldCondition(match=MatchAny)``, ``HasIdCondition``.
  별칭은 컬렉션 이름 자리에 그대로 쓴다.
- 임베딩: OpenAI 호환 ``POST {AI_GATEWAY_URL}/v1/embeddings {model, input:[..]}`` → ``data[].embedding``(``index`` 순 정렬).
  LiteLLM(별칭 ``embed``)과 Ollama(``/v1/embeddings``, 모델 ``bge-m3``) 모두 같은 형식.
  인증 ``Authorization: Bearer $LITELLM_MASTER_KEY``(있을 때만) — 값은 로그에 남기지 않는다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import httpx
from elasticsearch import Elasticsearch, helpers
from qdrant_client import QdrantClient, models

from .chunking import Chunk
from .config import Settings

log = logging.getLogger("retrieval.backends")


class UpstreamError(RuntimeError):
    """하위 저장소·임베딩 호출 실패(HTTP 503 으로 변환)."""

    def __init__(self, upstream: str, message: str):
        super().__init__(f"{upstream}: {message}")
        self.upstream = upstream


@dataclass
class Filters:
    """검색 필터(ES·Qdrant 에 같게 건다). 값은 색인에 저장된 값 그대로(doc_type 은 저장값 protocol_public 등)."""

    doc_types: list[str] = field(default_factory=list)
    msg_ids: list[str] = field(default_factory=list)
    doc_ids: list[str] = field(default_factory=list)
    licenses: list[str] = field(default_factory=list)

    def es(self) -> list[dict]:
        out: list[dict] = []
        if self.doc_types:
            out.append({"terms": {"doc_type": self.doc_types}})
        if self.msg_ids:
            out.append({"terms": {"msg_id": self.msg_ids}})
        if self.doc_ids:
            out.append({"terms": {"doc_id": self.doc_ids}})
        if self.licenses:
            out.append({"terms": {"license": self.licenses}})
        return out

    def qdrant(self) -> list[Any]:
        must: list[Any] = []
        for key, vals in (("doc_type", self.doc_types), ("msg_id", self.msg_ids), ("doc_id", self.doc_ids),
                          ("license", self.licenses)):
            if vals:
                must.append(models.FieldCondition(key=key, match=models.MatchAny(any=list(vals))))
        return must


class Embedder:
    """AI Gateway ``embed`` 별칭(bge-m3, 1024차원) 또는 OpenAI 호환 임베딩 서버 호출."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.s = settings
        self.client = client or httpx.Client(base_url=settings.ai_gateway_url, timeout=settings.http_timeout_s)

    def _headers(self) -> dict:
        h = {"content-type": "application/json"}
        if self.s.litellm_master_key:
            h["authorization"] = f"Bearer {self.s.litellm_master_key}"
        return h

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        bs = max(1, self.s.embed_batch_size)
        for i in range(0, len(texts), bs):
            batch = texts[i : i + bs]
            try:
                r = self.client.post("/v1/embeddings", json={"model": self.s.embed_model, "input": batch}, headers=self._headers())
            except httpx.HTTPError as e:
                raise UpstreamError("ai-gateway", type(e).__name__) from e
            if r.status_code != 200:
                raise UpstreamError("ai-gateway", f"HTTP {r.status_code}")
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            vecs = [d["embedding"] for d in data]
            if len(vecs) != len(batch) or any(len(v) != self.s.embed_dim for v in vecs):
                raise UpstreamError("ai-gateway", f"embedding shape mismatch (expected {len(batch)}x{self.s.embed_dim})")
            out.extend(vecs)
        return out

    def health(self) -> str:
        try:
            r = self.client.get(self.s.ai_gateway_health_path, headers=self._headers(), timeout=5.0)
            return "ok" if r.status_code == 200 else f"error: HTTP {r.status_code}"
        except httpx.HTTPError as e:
            return f"error: {type(e).__name__}"


class Lexical:
    """Elasticsearch 별칭 fmc-kb — BM25(nori ko_text + 표준 분석기 body.std) + msg_id 가중."""

    def __init__(self, settings: Settings, client: Elasticsearch | None = None):
        self.s = settings
        self.es = client or Elasticsearch(settings.es_url, request_timeout=settings.http_timeout_s)

    def build_query(self, query: str, flt: Filters | None, query_msg_ids: list[str] | None,
                    only_ids: list[str] | None = None) -> dict:
        """BM25 질의 본문. nori 는 'S6F11'을 s·6·f·11 로 쪼개므로(W1-P3-02 실측) body.std 로 통째 토큰도 맞춘다.
        질의에 메시지 번호가 있으면 그 번호를 가진 청크에 msg_id term 가중(should)을 더한다 — 거르지는 않는다."""
        # section 은 keyword 매핑이라 전문 검색 필드에 넣지 않는다
        should: list[dict] = [
            {"multi_match": {"query": query, "fields": ["title", "body", "body.std"], "type": "best_fields"}}
        ]
        for mid in query_msg_ids or []:
            should.append({"term": {"msg_id": {"value": mid, "boost": self.s.msg_boost}}})
        filters = (flt.es() if flt else [])
        if only_ids is not None:
            filters = filters + [{"ids": {"values": only_ids}}]
        return {"bool": {"should": should, "minimum_should_match": 1, "filter": filters}}

    def search(self, query: str, size: int, flt: Filters | None = None, query_msg_ids: list[str] | None = None,
               only_ids: list[str] | None = None) -> tuple[list[tuple[str, float, dict]], int]:
        """BM25 상위 size 개와 일치 청크 수: ([(chunk_id, score, _source)], matched_total)."""
        q = self.build_query(query, flt, query_msg_ids, only_ids)
        try:
            r = self.es.search(index=self.s.es_alias, query=q, size=size, track_total_hits=True)
        except Exception as e:  # elastic_transport 예외 계열 전체
            raise UpstreamError("elasticsearch", type(e).__name__) from e
        hits = [(h["_id"], float(h["_score"]), h["_source"]) for h in r["hits"]["hits"]]
        return hits, int(r["hits"]["total"]["value"])

    def search_by_msg(self, query: str, msg_ids: list[str], size: int, flt: Filters | None = None) -> list[tuple[str, float, dict]]:
        """질의 메시지 번호를 가진 청크만(msg_id terms 필터), 질의 BM25 순 — RRF 의 세 번째 목록('msg')."""
        if not msg_ids:
            return []
        filters = (flt.es() if flt else []) + [{"terms": {"msg_id": msg_ids}}]
        q = {"bool": {"should": [{"multi_match": {"query": query, "fields": ["title", "body", "body.std"]}}],
                      "minimum_should_match": 0, "filter": filters}}
        try:
            r = self.es.search(index=self.s.es_alias, query=q, size=size)
        except Exception as e:
            raise UpstreamError("elasticsearch", type(e).__name__) from e
        return [(h["_id"], float(h["_score"] or 0.0), h["_source"]) for h in r["hits"]["hits"]]

    def index_chunks(self, chunks: list[Chunk]) -> dict:
        """chunk_id 를 _id 로 색인(덮어쓰기 → 멱등). 시드에 없는 옛 청크는 삭제."""
        actions = ({"_index": self.s.es_alias, "_id": c.chunk_id, "_source": c.es_source()} for c in chunks)
        try:
            ok, errors = helpers.bulk(self.es, actions, raise_on_error=False)
            pruned = self.es.delete_by_query(
                index=self.s.es_alias,
                query={"bool": {"must_not": {"ids": {"values": [c.chunk_id for c in chunks]}}}},
                refresh=True,
                conflicts="proceed",
            )
            self.es.indices.refresh(index=self.s.es_alias)
            count = self.es.count(index=self.s.es_alias)["count"]
        except Exception as e:
            raise UpstreamError("elasticsearch", type(e).__name__) from e
        if errors:
            raise UpstreamError("elasticsearch", f"bulk errors: {len(errors)}")
        return {"indexed": ok, "pruned": int(pruned.get("deleted", 0)), "count": int(count)}

    def health(self) -> str:
        try:
            return "ok" if self.es.ping() else "error: ping failed"
        except Exception as e:
            return f"error: {type(e).__name__}"


class Vector:
    """Qdrant 별칭 fmc-kb — 코사인."""

    def __init__(self, settings: Settings, client: QdrantClient | None = None):
        self.s = settings
        self.qd = client or QdrantClient(url=settings.qdrant_url, timeout=int(settings.http_timeout_s))

    def search(self, vector: list[float], limit: int, flt: Filters | None = None,
               only_point_ids: list[str] | None = None) -> list[tuple[str, float, dict]]:
        """벡터 상위 limit 개: [(chunk_id, cosine, payload)]."""
        must = flt.qdrant() if flt else []
        if only_point_ids is not None:
            must = [models.HasIdCondition(has_id=only_point_ids)] + must
        qf = models.Filter(must=must) if must else None
        try:
            r = self.qd.query_points(collection_name=self.s.qdrant_alias, query=vector, query_filter=qf, limit=limit, with_payload=True)
        except Exception as e:
            raise UpstreamError("qdrant", type(e).__name__) from e
        return [(p.payload["chunk_id"], float(p.score), p.payload) for p in r.points]

    def upsert_chunks(self, chunks: list[Chunk], vectors: list[list[float]]) -> dict:
        points = [models.PointStruct(id=c.point_id, vector=v, payload=c.qdrant_payload()) for c, v in zip(chunks, vectors, strict=True)]
        keep = [c.point_id for c in chunks]
        try:
            for i in range(0, len(points), 64):
                self.qd.upsert(collection_name=self.s.qdrant_alias, points=points[i : i + 64], wait=True)
            before = self.qd.count(collection_name=self.s.qdrant_alias, exact=True).count
            # 시드에 없는 옛 포인트 삭제(청킹 변경 후 재적재해도 남는 찌꺼기 방지)
            self.qd.delete(
                collection_name=self.s.qdrant_alias,
                points_selector=models.FilterSelector(filter=models.Filter(must_not=[models.HasIdCondition(has_id=keep)])),
                wait=True,
            )
            count = self.qd.count(collection_name=self.s.qdrant_alias, exact=True).count
        except Exception as e:
            raise UpstreamError("qdrant", type(e).__name__) from e
        return {"indexed": len(points), "pruned": int(before - count), "count": int(count)}

    def health(self) -> str:
        try:
            info = self.qd.get_collection(collection_name=self.s.qdrant_alias)
            return "ok" if info is not None else "error: no collection"
        except Exception as e:
            return f"error: {type(e).__name__}"
