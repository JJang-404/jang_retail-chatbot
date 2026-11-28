"""HTTP API — 가짜 저장소(샘플 재생 결과)·고정 시계로 돈다. 계약 형식(Error·X-Request-Id·400/404/503)까지 본다."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.main import create_app
from tests.fakes import FixedClock


@pytest.fixture()
def client_at(replayed):
    sim, repo, _ = replayed

    def make(sec: float | None = None):
        t = sim.start + timedelta(seconds=sec) if sec is not None else repo.max_ingested("sample")
        return TestClient(create_app(Settings(), repo, FixedClock(t)))

    return make


def test_경로상태_통신끊김_중이면_원인구간_LINK와_마지막수신_담당(client_at):
    c = client_at(295)  # A02 LINK-03 끊김(240~300초) 중
    r = c.get("/api/fmc/equipment/EQP-03/path", headers={"X-Request-Id": "req-1"})
    assert r.status_code == 200 and r.headers["X-Request-Id"] == "req-1"
    b = r.json()
    assert b["diagnosis"]["hop_id"] == "LINK-03" and b["diagnosis"]["state"] == "down"
    assert b["diagnosis"]["owner"] == "네트워크 담당"
    assert "마지막 수신" in b["diagnosis"]["message"]  # FMC-F003-AC1 3항목(원인 구간·마지막 수신·담당)의 근거
    assert [h["hop_id"] for h in b["hops"]] == ["EQP-03", "LINK-03", "COL-01"]
    link = b["hops"][1]
    assert link["state"] == "down" and link["last_seen"].startswith("2026-01-05T00:03:") and link["expected_s"] == 10
    assert b["simulated"] is True and b["as_of"] == "2026-01-05T00:04:55.000Z"


def test_경로상태_정상_시각에는_원인_없음(client_at):
    b = client_at(40).get("/api/fmc/equipment/EQP-07/path").json()
    assert b["diagnosis"]["hop_id"] is None and b["diagnosis"]["state"] == "ok"
    assert all(h["state"] == "ok" for h in b["hops"])


def test_설비목록은_설비별_최악상태와_진단(client_at):
    b = client_at(295).get("/api/fmc/equipment").json()
    by = {i["equipment_id"]: i for i in b["items"]}
    assert set(by) == {"EQP-03", "EQP-07"}
    assert by["EQP-03"]["worst_state"] == "down" and by["EQP-03"]["diagnosis"]["hop_id"] == "LINK-03"
    assert isinstance(by["EQP-07"]["value_alarm"], bool)


def test_값판정_MFC_드리프트는_부품MFC로_분류되고_자동재인증_안함(client_at):
    b = client_at(225).get("/api/fmc/equipment/EQP-07/judgement").json()  # A08 시작(150초) 뒤, A05(260초) 전
    assert b["alarm"] is True and b["rule"] == "sigma5_single"
    assert b["classification"]["code"] == "part_mfc" and b["classification"]["similarity"] >= 0.6
    assert b["auto_requalify"] is False  # FMC-F002-AC5
    assert b["sensors"][0]["svid"] == 2001 and {"value", "expected", "z"} <= set(b["sensors"][0])
    assert b["recommended_action"] and b["wafer_id"].startswith("LOT-07")


def test_값판정_기준선_학습_전에는_알람없음(client_at):
    b = client_at(30).get("/api/fmc/equipment/EQP-03/judgement").json()
    assert b["alarm"] is False and b["rule"] is None and "기준선 학습 중" in b["recommended_action"]


def test_알람목록_필터_정렬_상한(client_at):
    c = client_at()
    allr = c.get("/api/fmc/alerts").json()["items"]
    assert len(allr) == 11
    assert [a["at_ts"] for a in allr] == sorted((a["at_ts"] for a in allr), reverse=True)
    assert all(a["hop_id"] and a["from_state"] and a["to_state"] for a in allr)  # 5항목(G-7 수정)
    eq = c.get("/api/fmc/alerts", params={"equipment_id": "EQP-07"}).json()["items"]
    assert eq and all(a["equipment_id"] == "EQP-07" for a in eq)
    assert len(c.get("/api/fmc/alerts", params={"limit": 2}).json()["items"]) == 2
    win = c.get("/api/fmc/alerts", params={"since": "2026-01-05T00:01:00Z", "until": "2026-01-05T00:02:30Z"}).json()
    assert win["items"] and all("00:01:00" <= a["at_ts"][11:19] <= "00:02:30" for a in win["items"])


@pytest.mark.parametrize("url", [
    "/api/fmc/alerts?limit=0", "/api/fmc/alerts?limit=1001", "/api/fmc/alerts?since=어제",
    "/api/fmc/alerts?equipment_id=eqp-03", "/api/fmc/equipment/eqp-03/path",
])
def test_형식오류는_400_BAD_REQUEST_계약_Error형식(client_at, url):
    r = client_at().get(url, headers={"X-Request-Id": "bad-1"})
    assert r.status_code == 400
    assert r.json()["code"] == "BAD_REQUEST" and r.json()["request_id"] == "bad-1"


def test_없는_설비는_404_NOT_FOUND(client_at):
    for u in ("/api/fmc/equipment/EQP-99/path", "/api/fmc/equipment/EQP-99/judgement"):
        r = client_at().get(u)
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_DB_사용불가면_503_UPSTREAM_ERROR_healthz_down(replayed):
    sim, repo, _ = replayed
    c = TestClient(create_app(Settings(), repo, FixedClock(sim.end)))
    assert c.get("/healthz").json() == {"status": "ok", "checks": {"postgres": "ok"}}
    repo.down = True
    try:
        h = c.get("/healthz")
        assert h.status_code == 503 and h.json()["status"] == "down"
        r = c.get("/api/fmc/equipment/EQP-03/path?run_id=sample")
        assert r.status_code == 503 and r.json()["code"] == "UPSTREAM_ERROR"
    finally:
        repo.down = False


def test_요청ID가_없으면_만들고_JSON로그_모든줄에_싣는다(replayed, capsys):
    sim, repo, _ = replayed
    c = TestClient(create_app(Settings(), repo, FixedClock(sim.end)))
    r = c.get("/api/fmc/alerts")
    rid = r.headers["X-Request-Id"]
    assert len(rid) == 32
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    req = [x for x in lines if x.get("msg") == "요청"]
    assert req and req[-1]["request_id"] == rid and req[-1]["service"] == "fmc-data" and req[-1]["status"] == 200
