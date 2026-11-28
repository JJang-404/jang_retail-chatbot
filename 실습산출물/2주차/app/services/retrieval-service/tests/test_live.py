"""실연동 테스트 — RUN_LIVE=1 이고 서비스가 RETRIEVAL_BASE_URL(기본 http://localhost:8001)에 떠 있을 때만 실행.

출처(J-6): 리테일 tests/test_live.py 구조를 복사한 뒤 FMC 질의(S6F11)로 바꾸고 그래프 검사를 지웠다.
"""

import os

import httpx
import pytest

BASE = os.getenv("RETRIEVAL_BASE_URL", "http://localhost:8001")
pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=BASE, timeout=120) as c:
        yield c


def test_live_health(client):
    assert client.get("/healthz").json()["status"] == "ok"


def test_live_ingest_idempotent(client):
    a = client.post("/ingest/seed").json()
    b = client.post("/ingest/seed").json()
    assert a["elasticsearch"]["count"] == b["elasticsearch"]["count"] == a["chunks"]["total"]
    assert a["qdrant"]["count"] == b["qdrant"]["count"] == a["chunks"]["total"]


def test_live_s6f11_in_top5(client):
    r = client.post("/search/hybrid", json={"query": "S6F11이 뭐예요?", "top_k": 5}).json()
    assert r["msg_in_top5"] is True
    assert "PUB-PDF-CE#c3" in [h["chunk_id"] for h in r["hits"]]
