"""모니터링 재설계 조회 API(W1-P3-06 §3-1) — 시뮬레이터 샘플 재생(가짜 저장소)·고정 시계."""

import json
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.main import create_app
from fmc_data.monitor import fit_baseline, flag_rule
from fmc_data.value_model import SV
from tests.fakes import FixedClock


@pytest.fixture()
def at(replayed):
    sim, repo, _ = replayed

    def make(sec: float | None = None, **kw):
        t = sim.start + timedelta(seconds=sec) if sec is not None else repo.max_ingested("sample")
        kw.setdefault("trend_baseline_wafers", 10)  # 샘플은 설비당 25매뿐 — 기본 25매(루프와 같음)면 기준선이 끝까지 안 고정된다
        return TestClient(create_app(Settings(**kw), repo, FixedClock(t)))

    return make


def test_정상_시각에는_장비_전부_normal_색0건(at):
    b = at(40).get("/api/fmc/equipment").json()
    assert [(i["equipment_id"], i["state"]) for i in b["items"]] == [("EQP-03", "normal"), ("EQP-07", "normal")]
    i = b["items"][0]
    for k in ("last_rx_age_s", "lot_id", "wafer_id", "recipe_id", "step_id", "chamber_id",
              "worst_state", "diagnosis", "value_alarm"):  # 새 필드 + 기존 계약 필드 그대로
        assert k in i
    assert i["lot_id"] == "LOT-03-0001" and i["wafer_id"].startswith("LOT-03-0001-W") and i["last_rx_age_s"] < 5


def test_통신끊김_중이면_down이고_마지막수신_경과가_길다(at):
    by = {i["equipment_id"]: i for i in at(295).get("/api/fmc/equipment").json()["items"]}
    assert by["EQP-03"]["state"] == "down" and by["EQP-03"]["last_rx_age_s"] > 40  # LINK-03 240~300초 끊김
    assert by["EQP-07"]["state"] == "anomaly"  # A08 MFC 드리프트(150초~) 값 판정 알람


def test_라인현황(at):
    b = at().get("/api/fmc/line/summary").json()
    assert b["equipment_total"] == 2
    assert b["normal"] + b["delayed"] + b["down"] + b["anomaly"] == 2
    assert b["alarms_today"] == 11 and b["freshness_max_s"] is not None
    assert set(b["kpi"]) >= {"fp_rate", "detection_rate", "judged_wafers"} and b["kpi"]["judged_wafers"] > 0
    assert b["simulated"] is True


def test_센서목록(at):
    b = at().get("/api/fmc/equipment/EQP-07/sensors").json()
    by = {i["svid"]: i for i in b["items"]}
    rcp = {1001, 1003, 1004, 1006, 1010, 1011, 1012, 1013, 9701, 2001, 2002}
    assert rcp <= set(by)
    assert all(by[s]["fdc_item"] and by[s]["sampling_hz"] == 1.0 for s in rcp)
    assert by[2001] == {"svid": 2001, "sensor_name": "NH3_FLOW", "unit": "sccm", "sampling_hz": 1.0, "fdc_item": True}
    assert all(not by[s]["fdc_item"] for s in set(by) - rcp)  # 세정 레시피 전용(9703·2003)


def test_추세_기준선과_이탈점(at):
    b = at().get("/api/fmc/equipment/EQP-07/trend", params={"svid": 2001}).json()
    assert (b["svid"], b["sensor_name"], b["unit"], b["stat"], b["mode"]) == (2001, "NH3_FLOW", "sccm", "mean", "pre")
    base = b["baseline"]
    assert base["learned_from_wafers"] == 10
    assert base["ucl"] == pytest.approx(base["mean"] + 3 * base["sigma"], abs=1e-5)
    assert base["lcl"] == pytest.approx(base["mean"] - 3 * base["sigma"], abs=1e-5)
    assert len(b["baseline_points"]) == 10 and 0 < len(b["points"]) <= 50
    p = b["points"]
    assert [x["ts"] for x in p] == sorted(x["ts"] for x in p)
    # 띠(±3σ) 밖 점은 있지만, 적색(flagged)은 판정 루프와 같은 규칙(5σ 1매·3매 연속 3σ)일 때만 — W1-P3-06 E
    assert any(abs(x["z"]) > 3 for x in p if x["z"] is not None)
    for i, x in enumerate(p):
        rule = flag_rule([y["z"] for y in p[: i + 1]])
        assert (x["rule"], x["flagged"]) == (rule, rule is not None)
    assert len(at().get("/api/fmc/equipment/EQP-07/trend", params={"svid": 2001, "wafers": 5}).json()["points"]) == 5


def test_추세_원본은_전처리와_다른_값(at):
    c = at()
    pre = c.get("/api/fmc/equipment/EQP-07/trend", params={"svid": 1011}).json()["points"]
    raw = c.get("/api/fmc/equipment/EQP-07/trend", params={"svid": 1011, "mode": "raw"}).json()["points"]
    # APC 개도: 원본은 PURGE·PUMP(100 %)까지 평균 → 전처리(DEP 안정 구간, 약 30 %)보다 크다
    assert all(r["value"] > q["value"] + 5 for r, q in zip(raw, pre))


def test_기준선_학습전이면_baseline_null_이탈없음(at):
    b = at(40).get("/api/fmc/equipment/EQP-03/trend", params={"svid": 1001}).json()
    assert b["baseline"] is None and b["points"] and not any(x["flagged"] for x in b["points"])


def test_웨이퍼_trace_원본은_모든점과_사유_전처리는_남은점(at):
    c = at()
    u = "/api/fmc/equipment/EQP-07/wafers/LOT-07-0001-W05/trace"
    raw = c.get(u, params={"svid": 2001, "mode": "raw"}).json()
    assert [s["step_id"] for s in raw["steps"]] == ["STABILIZE", "DEP", "PURGE", "PUMP"]
    assert len(raw["points"]) == 12 and raw["counts"] == {"kept": 5, "excluded": 7, "filled": 0}
    assert {p["reason"] for p in raw["points"] if p["status"] == "excluded"} == {"안정화 구간(Step 시작 후 3초 안)"}
    pre = c.get(u, params={"svid": 2001}).json()
    assert [p["status"] for p in pre["points"]] == ["kept"] * 5 and {p["step_id"] for p in pre["points"]} == {"DEP"}
    assert pre["summary"]["pre"]["mean"] == pytest.approx(sum(p["value"] for p in pre["points"]) / 5, abs=1e-5)


def test_전처리_설정을_바꾸면_5초_안에_다시_계산(at):
    c = at()
    u = "/api/fmc/equipment/EQP-07/trend"
    before = c.get(u, params={"svid": 1001}).json()["points"]
    t0 = time.perf_counter()
    r = c.put("/api/fmc/preprocess/config", json={"steps": ["DEP"], "settle_s": 0, "outlier": {"method": "iqr", "k": 1.5},
                                                  "missing": "drop", "resample_hz": 2, "summary": ["max", "mean"]})
    after = c.get(u, params={"svid": 1001}).json()
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200 and r.json()["summary"] == ["max", "mean"] and r.json()["updated_at"]
    assert after["stat"] == "max" and after["config"]["resample_hz"] == 2.0
    assert [p["value"] for p in after["points"]] != [p["value"] for p in before]
    assert elapsed < 5.0  # FMC-F010-AC3
    assert c.get("/api/fmc/preprocess/config").json()["steps"] == ["DEP"]


@pytest.mark.parametrize("body", [{"steps": []}, {"outlier": {"method": "x"}}, {"resample_hz": -1}, ["DEP"]])
def test_잘못된_전처리_설정은_400(at, body):
    r = at().put("/api/fmc/preprocess/config", json=body)
    assert r.status_code == 400 and r.json()["code"] == "BAD_REQUEST"


def test_전처리_설정은_파일에_저장되고_다시_읽힌다(replayed, tmp_path):
    sim, repo, _ = replayed
    f = tmp_path / "pre.json"
    c = TestClient(create_app(Settings(preprocess_file=str(f)), repo, FixedClock(sim.end)))
    c.put("/api/fmc/preprocess/config", json={"settle_s": 1.5})
    assert json.loads(f.read_text(encoding="utf-8"))["settle_s"] == 1.5
    c2 = TestClient(create_app(Settings(preprocess_file=str(f)), repo, FixedClock(sim.end)))
    assert c2.get("/api/fmc/preprocess/config").json()["settle_s"] == 1.5


def test_TTTM(at):
    b = at().get("/api/fmc/tttm", params={"svid": 1010}).json()
    assert [i["equipment_id"] for i in b["items"]] == ["EQP-03", "EQP-07"]
    d = [i["delta_sigma"] for i in b["items"]]
    assert d[0] == pytest.approx(-d[1], abs=1e-3) and all(i["n_wafers"] > 0 for i in b["items"])


@pytest.mark.parametrize("url,code", [
    ("/api/fmc/equipment/EQP-99/sensors", 404), ("/api/fmc/equipment/EQP-99/trend?svid=1001", 404),
    ("/api/fmc/equipment/EQP-07/trend", 400), ("/api/fmc/equipment/EQP-07/trend?svid=1001&mode=x", 400),
    ("/api/fmc/equipment/EQP-07/trend?svid=1001&wafers=0", 400),
    ("/api/fmc/equipment/EQP-07/wafers/LOT-99-W01/trace?svid=1001", 404),
    ("/api/fmc/equipment/EQP-07/wafers/lot/trace?svid=1001", 400), ("/api/fmc/tttm", 400),
])
def test_오류_형식(at, url, code):
    r = at().get(url)
    assert r.status_code == code and r.json()["code"] == {400: "BAD_REQUEST", 404: "NOT_FOUND"}[code]


def test_SQL_예시는_파일에서_읽고_없으면_빈목록(replayed, tmp_path):
    sim, repo, _ = replayed
    f = tmp_path / "ex.json"
    f.write_text(json.dumps([
        {"id": "q1", "kind": "question", "title": "끊김", "text": "EQP-03 데이터가 안 들어와요", "purpose": "p", "practice_note": "n"},
        {"id": "s1", "kind": "sql", "title": "신선도", "text": "SELECT 1", "purpose": "p", "practice_note": "n", "extra": 1},
        {"title": "text 없음"},
    ], ensure_ascii=False), encoding="utf-8")
    c = TestClient(create_app(Settings(sql_examples_file=str(f)), repo, FixedClock(sim.end)))
    items = c.get("/api/fmc/sql/examples").json()["items"]
    assert [i["id"] for i in items] == ["q1", "s1"] and items[1]["extra"] == 1
    assert [i["id"] for i in c.get("/api/fmc/sql/examples?kind=sql").json()["items"]] == ["s1"]
    none = TestClient(create_app(Settings(sql_examples_file=str(tmp_path / "없음.json")), repo, FixedClock(sim.end)))
    assert none.get("/api/fmc/sql/examples").json() == {"items": []}


def test_적색_규칙은_5시그마_1매_또는_3매연속_3시그마():
    assert flag_rule([0.5, 3.2]) is None  # 띠 밖 1매는 적색 아님
    assert flag_rule([-5.1]) == "sigma5_single"
    assert flag_rule([3.1, 3.4, 3.2]) == "run3_sigma3"
    assert flag_rule([3.1, -3.4, 3.2]) is None  # 다른 쪽이면 연속 아님
    assert flag_rule([3.1, None, 3.2]) is None and flag_rule([None]) is None


def test_기준선_사전값_기울기와_공칭시그마_하한():
    # 10매(세정 후 0~9매), 값 = 40 + 0.4×매수 + 작은 흔들림 — 배운 σ는 공칭 0.3보다 작다
    noise = [0.05, -0.04, 0.03, -0.02, 0.01, -0.05, 0.04, -0.03, 0.02, -0.01]
    pairs = [({"wafer_id": f"W{i}", "first_ts": None, "since": i}, 40 + 0.4 * i + noise[i]) for i in range(10)]
    pairs = [({**w, "first_ts": __import__("datetime").datetime(2026, 11, 27)}, v) for w, v in pairs]
    b = fit_baseline(pairs, prior=SV[1010])
    assert b["slope_per_wafer"] == SV[1010].slope and b["sigma"] == SV[1010].sd
    learned = fit_baseline(pairs)
    assert learned["sigma"] < SV[1010].sd  # 사전값이 없으면 10매로 배운 좁은 σ
