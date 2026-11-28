"""API 계층 — 가짜 백엔드로 네트워크 없이 엔드포인트·필드·메시지 번호 가중/필터·게이트·오류 형식을 확인한다.

출처(J-6): 리테일 tests/test_api.py 의 가짜 백엔드 패턴을 복사한 뒤 FMC 코퍼스·필드로 바꿨다(그래프 테스트 삭제).
"""

from fastapi.testclient import TestClient

from retrieval_service.backends import UpstreamError
from retrieval_service.chunking import chunk_point_id
from retrieval_service.config import Settings
from retrieval_service.main import create_app
from retrieval_service.service import Backends

SRC = {"source_url": "https://example.org/gem", "accessed_at": "2026-11-27", "license": "저작권 표기",
       "redistribution": "요약·링크만", "doc_type": "protocol_public"}
DOCS = {
    "PUB-PDF-CE#c3": {"doc_id": "PUB-PDF-CE", "title": "GEM 수집 이벤트와 이벤트 보고", "section": "S6F11 이벤트 보고",
                      "msg_id": ["S6F11"], "body": "S6F11은 설비가 수집 이벤트가 일어났음을 호스트에 알리는 이벤트 보고 메시지다. "
                                                    "연결된 보고가 있으면 데이터가 함께 실린다."},
    "PUB-PDF-CE#c1": {"doc_id": "PUB-PDF-CE", "title": "GEM 수집 이벤트와 이벤트 보고", "section": "수집 이벤트(CEID)",
                      "msg_id": [], "body": "수집 이벤트는 호스트가 알고 싶은 일이 설비에서 일어났다는 알림이다."},
    "PUB-PDF-POLL#c3": {"doc_id": "PUB-PDF-POLL", "title": "GEM 데이터 수집 — 폴링", "section": "트레이스 데이터 수집",
                        "msg_id": ["S2F23", "S6F1"], "body": "호스트는 S2F23으로 트레이스를 정의한다. 설비는 S6F1로 보고를 보낸다."},
}


def src(cid):
    return {**SRC, **DOCS[cid], "chunk_id": cid}


class FakeEmbedder:
    def embed(self, texts):
        return [[0.0] * 4 for _ in texts]

    def health(self):
        return "ok"


class FakeLexical:
    def __init__(self):
        self.calls = []

    def search(self, query, size, flt=None, query_msg_ids=None, only_ids=None):
        self.calls.append(("bm25", query_msg_ids, flt))
        order = [("PUB-PDF-CE#c1", 7.0), ("PUB-PDF-POLL#c3", 5.0)]
        if flt and flt.msg_ids:
            order = [(c, s) for c, s in order if set(DOCS[c]["msg_id"]) & set(flt.msg_ids)]
        if only_ids is not None:
            order = [(c, 1.5) for c in only_ids if c == "PUB-PDF-CE#c3"]
        return [(c, s, src(c)) for c, s in order], len(order)

    def search_by_msg(self, query, msg_ids, size, flt=None):
        self.calls.append(("msg", msg_ids, flt))
        return [(c, 9.0, src(c)) for c in DOCS if set(DOCS[c]["msg_id"]) & set(msg_ids)]

    def health(self):
        return "ok"


class FakeVector:
    def search(self, vector, limit, flt=None, only_point_ids=None):
        rows = [("PUB-PDF-CE#c3", 0.71), ("PUB-PDF-CE#c1", 0.66)]
        if only_point_ids is not None:
            rows = [("PUB-PDF-POLL#c3", 0.41)] if chunk_point_id("PUB-PDF-POLL#c3") in only_point_ids else []
        return [(c, s, src(c)) for c, s in rows]

    def health(self):
        return "error: ConnectError"


def make_client(threshold=0.6, lexical=None):
    s = Settings(threshold=threshold, es_url="http://es", qdrant_url="http://qd")
    b = Backends(FakeEmbedder(), lexical or FakeLexical(), FakeVector())
    return TestClient(create_app(s, b))


def test_hybrid_msg_id_query_fields_and_gate():
    lex = FakeLexical()
    with make_client(lexical=lex) as c:
        r = c.post("/v1/search/hybrid", json={"query": "S6F11이 뭐예요?", "k": 5}, headers={"X-Request-Id": "rid-1"})
    assert r.status_code == 200 and r.headers["X-Request-Id"] == "rid-1"
    body = r.json()
    assert body["query_message_ids"] == ["S6F11"] and body["msg_in_top5"] is True
    top = body["hits"][0]
    assert top["chunk_id"] == "PUB-PDF-CE#c3"  # 벡터 1위 + 메시지 번호 목록 1위
    assert top["ranks"] == {"vector": 1, "msg": 1} and top["score_bm25"] == 1.5  # BM25 점수 보충
    for key in ("doc_id", "title", "snippet", "score", "source_url", "msg_id", "message_ids", "accessed_on", "license"):
        assert key in top
    assert top["msg_id"] == ["S6F11"] and top["doc_type"] == "protocol" and top["accessed_on"] == "2026-11-27"
    assert top["snippet"].startswith("S6F11은")
    assert body["top_score"] == 0.71 and body["threshold_passed"] is True
    assert body["gate"]["query_message_ids"] == ["S6F11"] and body["gate"]["missing_message_ids"] == []
    assert ("bm25", ["S6F11"], lex.calls[0][2]) == lex.calls[0]  # 질의 번호는 BM25 가중으로 전달
    assert lex.calls[0][2].msg_ids == []  # 질의 번호는 필터가 아님


def test_prompt_alias_path_top_k_and_filters():
    lex = FakeLexical()
    with make_client(lexical=lex) as c:
        r = c.post("/search/hybrid", json={"query": "트레이스 보고", "top_k": 1,
                                           "filters": {"msg_ids": ["s6f1"], "doc_types": ["protocol"]}})
    body = r.json()
    assert r.status_code == 200 and len(body["hits"]) == 1
    flt = lex.calls[0][2]
    assert flt.msg_ids == ["S6F1"] and flt.doc_types == ["protocol", "protocol_public"]
    assert body["query_message_ids"] == [] and body["msg_in_top5"] is None


def test_missing_msg_in_top_k_fails_gate():
    with make_client() as c:
        body = c.post("/v1/search/hybrid", json={"query": "S9F9 는?", "k": 2}).json()
    assert body["msg_in_top5"] is False and body["threshold_passed"] is False
    assert body["gate"]["missing_message_ids"] == ["S9F9"]


def test_threshold_setting():
    with make_client(threshold=0.9) as c:
        body = c.post("/v1/search/hybrid", json={"query": "수집 이벤트"}).json()
    assert body["threshold"] == 0.9 and body["threshold_passed"] is False


def test_validation_error_is_400_with_error_schema():
    with make_client() as c:
        r1 = c.post("/v1/search/hybrid", json={"query": "", "k": 99}, headers={"X-Request-Id": "rid-2"})
        r2 = c.post("/v1/search/hybrid", json={"query": "x", "filters": {"msg_ids": ["S6"]}})
        r3 = c.post("/v1/search/hybrid", json={"query": "x", "doc_types": ["faq"]})
    assert r1.status_code == 400 and r1.json()["code"] == "BAD_INPUT" and r1.json()["request_id"] == "rid-2"
    assert r2.status_code == 400 and r3.status_code == 400


def test_healthz_reports_each_dependency():
    with make_client() as c:
        r = c.get("/healthz")
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "checks": {"elasticsearch": "ok", "qdrant": "error: ConnectError", "ai_gateway": "ok"}}


def test_upstream_error_is_503():
    class Broken(FakeEmbedder):
        def embed(self, texts):
            raise UpstreamError("ai-gateway", "HTTP 401")

    b = Backends(Broken(), FakeLexical(), FakeVector())
    with TestClient(create_app(Settings(), b)) as c:
        r = c.post("/v1/search/hybrid", json={"query": "S6F11"})
    assert r.status_code == 503 and r.json()["code"] == "UPSTREAM_ERROR"


def test_ingest_is_idempotent_with_fake_stores():
    class Store:
        def __init__(self):
            self.ids = set()

        def index_chunks(self, chunks):
            self.ids |= {x.chunk_id for x in chunks}
            return {"indexed": len(chunks), "pruned": 0, "count": len(self.ids)}

        def upsert_chunks(self, chunks, vectors):
            assert len(chunks) == len(vectors)
            self.ids |= {x.chunk_id for x in chunks}
            return {"indexed": len(chunks), "pruned": 0, "count": len(self.ids)}

    class L(FakeLexical, Store):
        def __init__(self):
            FakeLexical.__init__(self)
            Store.__init__(self)

    class V(FakeVector, Store):
        def __init__(self):
            Store.__init__(self)

    b = Backends(FakeEmbedder(), L(), V())
    with TestClient(create_app(Settings(embed_dim=4), b)) as c:
        r1 = c.post("/v1/ingest/seed").json()
        r2 = c.post("/ingest/seed").json()
    assert r1["chunks"]["total"] == 27 and r1["rejected_docs"] == []
    assert r1["elasticsearch"]["count"] == r2["elasticsearch"]["count"] == 27
    assert r1["qdrant"]["count"] == r2["qdrant"]["count"] == 27
    assert r1["chunks"]["by_doc_type"] == {"protocol": 27}


def test_seed_missing_is_404():
    b = Backends(FakeEmbedder(), FakeLexical(), FakeVector())
    with TestClient(create_app(Settings(seed_dir="/nonexistent-seed"), b)) as c:
        r = c.post("/v1/ingest/seed")
    assert r.status_code == 404 and r.json()["code"] == "SEED_NOT_FOUND"


def test_secrets_not_in_public_config():
    s = Settings(litellm_master_key="sk-should-not-leak")
    assert "should-not-leak" not in str(s.public_dict()) + repr(s)
