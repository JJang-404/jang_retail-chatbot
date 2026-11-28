"""수집 로그 GET /api/fmc/logs (계약 0.3.0, W1-P3-06 T) — 가짜 저장소로 병합·거르기·상한·심각도·계약을 본다.
실제 SQL(PgRepo.logs)은 FMC_DATA_TEST_DSN이 있을 때만 test_logs_pg가 본다."""

import os
from datetime import datetime, timedelta, timezone

import pytest
import yaml
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.main import create_app
from tests.conftest import CONTRACT
from tests.fakes import FakeRepo, FixedClock
from tests.openapi_check import validate

T0 = datetime(2026, 11, 28, 6, 0, 0, tzinfo=timezone.utc)
RUN = "r1"
EQS = [f"EQP-0{i}" for i in range(1, 9)]


def _iso(t):
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _tr(i, eq, t, **extra):
    return {"record_type": "trace", "collect_id": f"{eq}:T:{i}", "equipment_id": eq, "svid": 1001, "value": 1.5 + i,
            "received_ts": _iso(t), "event_ts": _iso(t), "wafer_id": f"LOT-{eq[-2:]}-W01", "sensor_name": "HF_VRMS", **extra}


def _hb(i, eq, t):
    return {"record_type": "heartbeat", "collect_id": f"{eq}:H:{i}", "equipment_id": eq, "hop_id": f"LINK-{eq[-2:]}",
            "hb_kind": "linktest", "expected_interval_s": 10, "received_ts": _iso(t), "event_ts": _iso(t)}


def _alert(eq, t, frm, to, hop="LINK-03", msg="알람"):
    return {"at_ts": t, "equipment_id": eq, "hop_id": hop, "from_state": frm, "to_state": to, "message": msg}


@pytest.fixture()
def repo():
    r = FakeRepo()
    recs = [_tr(0, "EQP-01", T0 + timedelta(seconds=10)),
            _tr(1, "EQP-01", T0 + timedelta(seconds=40), spooled=True, spool_delay_s=12.5),
            _tr(2, "EQP-02", T0 + timedelta(seconds=30)),
            _hb(0, "EQP-01", T0 + timedelta(seconds=20)), _hb(1, "EQP-02", T0 + timedelta(seconds=50))]
    r.load(recs, T0 + timedelta(minutes=5), RUN)
    r.insert_alerts(RUN, [_alert("EQP-01", T0 + timedelta(seconds=60), "ok", "down", msg="EQP-01 LINK-03 끊김"),
                          _alert("EQP-02", T0 + timedelta(seconds=35), "ok", "delayed", msg="EQP-02 지연"),
                          _alert("EQP-01", T0 + timedelta(seconds=45), "ok", "anomaly", hop="VALUE", msg="EQP-01 값 이상"),
                          _alert("EQP-01", T0 + timedelta(seconds=70), "down", "ok", msg="EQP-01 복귀")])
    return r


@pytest.fixture()
def c(repo):
    return TestClient(create_app(Settings(), repo, FixedClock(T0 + timedelta(minutes=5))))


def _get(c, **p):
    r = c.get("/api/fmc/logs", params={"run_id": RUN, **p})
    assert r.status_code == 200, r.text
    return r.json()


def test_세_소스를_시간_역순_하나로_합친다(c):
    b = _get(c)
    ts = [i["ts"] for i in b["items"]]
    assert len(ts) == 9 and ts == sorted(ts, reverse=True)
    assert {i["source"] for i in b["items"]} == {"trace", "heartbeat", "alert"}
    assert b["truncated"] is False and b["simulated"] is True
    assert [i["source"] for i in b["items"][:3]] == ["alert", "alert", "heartbeat"]  # 70s 복귀·60s 끊김·50s 생존 신호


def test_거르기_설비_소스_심각도(c):
    assert {i["equipment_id"] for i in _get(c, equipment_id="EQP-02")["items"]} == {"EQP-02"}
    assert {i["source"] for i in _get(c, source="heartbeat")["items"]} == {"heartbeat"}
    assert [i["level"] for i in _get(c, source="alert", level="alarm")["items"]] == ["alarm", "alarm"]
    assert all(i["level"] == "info" for i in _get(c, level="info")["items"])
    assert {i["source"] for i in _get(c, level="alarm")["items"]} == {"alert"}  # trace·heartbeat에는 alarm이 없다


def test_글자_검색_q(c):
    b = _get(c, q="끊김")
    assert [i["text"] for i in b["items"]] == ["EQP-01 LINK-03 끊김"]
    assert len(_get(c, q="eqp-02")["items"]) >= 3  # 대소문자 무시
    assert _get(c, q="없는글자")["items"] == []


def test_심각도_매핑_스풀_재전송은_warn(c):
    b = _get(c)
    lv = {(i["source"], i["detail"].get("to_state") or i["detail"].get("spooled")): i["level"] for i in b["items"]
          if i["source"] == "alert" or i["detail"].get("spooled")}
    assert lv == {("alert", "down"): "alarm", ("alert", "anomaly"): "alarm", ("alert", "delayed"): "warn",
                  ("alert", "ok"): "info", ("trace", True): "warn"}
    sp = _get(c, level="warn", source="trace")["items"]
    assert len(sp) == 1 and sp[0]["detail"]["spooled"] is True and sp[0]["detail"]["spool_delay_s"] == 12.5
    assert [i["level"] for i in _get(c, source="trace", level="info")["items"]] == ["info", "info"]


def test_항목_모양_값이상은_구간_없음(c):
    items = _get(c)["items"]
    for i in items:
        assert {"ts", "source", "level", "equipment_id", "hop_id", "wafer_id", "text", "detail"} <= set(i) and i["text"]
    v = next(i for i in items if i["text"] == "EQP-01 값 이상")
    assert v["hop_id"] is None
    t = next(i for i in items if i["source"] == "trace")
    assert t["wafer_id"] and t["detail"]["svid"] == 1001


def test_300줄_상한과_truncated():
    r = FakeRepo()
    r.load([_tr(i, "EQP-03", T0 + timedelta(seconds=i)) for i in range(301)], T0, RUN)
    c = TestClient(create_app(Settings(), r, FixedClock(T0)))
    b = _get(c, limit=300)
    assert len(b["items"]) == 300 and b["truncated"] is True
    assert b["items"][0]["ts"] > b["items"][-1]["ts"]
    assert _get(c, limit=300, q="EQP-03")["truncated"] is True
    assert _get(c, limit=300, source="alert")["truncated"] is False
    assert len(_get(c)["items"]) == 200  # 기본값
    assert c.get("/api/fmc/logs", params={"run_id": RUN, "limit": 301}).status_code == 400
    assert c.get("/api/fmc/logs", params={"run_id": RUN, "limit": 0}).status_code == 400


def test_기록_없는_장비도_8대_모두_빈_목록(c):
    for eq in EQS:
        r = c.get("/api/fmc/logs", params={"run_id": RUN, "equipment_id": eq})
        assert r.status_code == 200
        if eq not in ("EQP-01", "EQP-02"):
            assert r.json()["items"] == [] and r.json()["truncated"] is False


def test_잘못된_입력은_400(c):
    for p in ({"source": "x"}, {"level": "fatal"}, {"q": "가" * 101}, {"equipment_id": "eqp-01"}):
        assert c.get("/api/fmc/logs", params={"run_id": RUN, **p}).status_code == 400, p


def test_실행_없으면_빈_목록():
    c = TestClient(create_app(Settings(), FakeRepo(), FixedClock(T0)))
    assert c.get("/api/fmc/logs").json() == {"items": [], "truncated": False, "simulated": True}


def test_응답이_계약_0_3_0_스키마를_지킨다(c):
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert spec["info"]["version"] == "0.3.0"
    op = spec["paths"]["/api/fmc/logs"]["get"]
    assert op["operationId"] == "listLogs"
    schema = op["responses"]["200"]["content"]["application/json"]["schema"]
    assert validate(_get(c), schema, spec) == []
    assert validate(_get(c, equipment_id="EQP-08"), schema, spec) == []
    params = {p["name"] for p in op["parameters"] if "name" in p}
    assert {"limit", "equipment_id", "source", "level", "q"} <= params
    got = c.app.openapi()["paths"]["/api/fmc/logs"]["get"]
    assert got["operationId"] == "listLogs" and {p["name"] for p in got["parameters"]} >= params


PG = os.environ.get("FMC_DATA_TEST_DSN")


@pytest.mark.pg
@pytest.mark.skipif(not PG, reason="FMC_DATA_TEST_DSN 없음")
def test_logs_pg_실제_SQL():
    """PgRepo.logs의 SQL(문장 조립·level·q·LIMIT)을 시험 DB에서. run_id 전용(pytest-logs), 끝나면 지운다."""
    from fmc_data.repo import PgRepo

    run = "pytest-logs"
    r = PgRepo(PG)
    r.reset_run(run)
    try:
        r.load([_tr(0, "EQP-01", T0), _tr(1, "EQP-01", T0 + timedelta(seconds=5), spooled=True, spool_delay_s=3.2),
                _tr(2, "EQP-02", T0 + timedelta(seconds=7)), _hb(0, "EQP-01", T0 + timedelta(seconds=6))], T0, run)
        r.insert_alerts(run, [_alert("EQP-01", T0 + timedelta(seconds=8), "ok", "down", msg="EQP-01 LINK-01 끊김"),
                              _alert("EQP-01", T0 + timedelta(seconds=9), "ok", "anomaly", hop="VALUE",
                                     msg='{"kind": "value", "group": "rf", "text": "EQP-01 값 이상(RF) \\"a\\"", "items": null}')])
        rows = r.logs(run, None, None, None, None, 50)
        assert [x["source"] for x in rows] == ["alert", "alert", "trace", "heartbeat", "trace", "trace"]
        assert rows[0]["text"] == 'EQP-01 값 이상(RF) "a"' and rows[0]["hop_id"] is None and rows[0]["level"] == "alarm"
        assert rows[1]["level"] == "alarm" and rows[1]["detail"]["to_state"] == "down"
        sp = next(x for x in rows if x["level"] == "warn")
        assert "스풀 재전송" in sp["text"] and sp["detail"]["spool_delay_s"] == 3.2 and sp["wafer_id"]
        assert len(r.logs(run, None, None, None, None, 2)) == 3  # limit+1
        assert {x["equipment_id"] for x in r.logs(run, "EQP-02", None, None, None, 50)} == {"EQP-02"}
        assert r.logs(run, "EQP-08", None, None, None, 50) == []
        assert [x["level"] for x in r.logs(run, None, "trace", "warn", None, 50)] == ["warn"]
        assert len(r.logs(run, None, None, "info", "끊김", 50)) == 0 and len(r.logs(run, None, None, None, "끊김", 50)) == 1
    finally:
        r.reset_run(run)
