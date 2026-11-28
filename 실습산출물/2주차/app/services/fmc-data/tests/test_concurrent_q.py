"""W1-P3-06 Q 동시 다발 이상(계약 0.3.0) — 한 장비에 값 이상(센서 계통마다)·경로 이상(구간마다)이 여러 개 있어도 모두 보인다.

합성 실행(test_consistency_o와 같은 모양: 웨이퍼 15초, 장비 heartbeat 5초·통신 10초)을 시간 순서로 적재하며 판정 루프를 돈다.
  · EQP-01: gas(A07 모양 NH3 +8σ) 웨이퍼 30~끝 + thermal(A08 모양 HTR_PV +7σ·HTR_OUT −8.75σ) 웨이퍼 36~45
    → T1(웨이퍼 42)에 계통 2개, 끝(웨이퍼 60)에는 thermal만 복귀하고 gas는 그대로.
  · EQP-02: 웨이퍼 50부터 장비·통신 heartbeat와 trace가 끊김(수집기는 살아 있음) → 경로 이상 구간 2개(LINK 원인 + 장비 '확인 불가').
  · EQP-03: gas 이상 웨이퍼 30~ 뒤 웨이퍼 50부터 끊김 → 끊김 + 값 이상이 함께(state = down, states = [down, anomaly]).
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta

import pytest
import yaml
from fastapi.testclient import TestClient

from fmc_data.alerts import VALUE_HOP, value_alert_row, value_states
from fmc_data.config import Settings
from fmc_data.judge_loop import JudgeLoop
from fmc_data.main import create_app
from fmc_data.service import FmcData
from fmc_data.value_model import GROUP_OF, GROUPS, SENSORS
from tests.conftest import CONTRACT
from tests.fakes import FakeRepo, FixedClock
from tests.openapi_check import validate
from tests.test_consistency_o import PERIOD, STEPS, T0, _ts

EQS = ["EQP-01", "EQP-02", "EQP-03", "EQP-04"]
N = 60
CUT = 50  # EQP-02·EQP-03 끊김 시작 웨이퍼
T1 = T0 + timedelta(seconds=PERIOD * 42)
END = T0 + timedelta(seconds=PERIOD * N)
INJECTED = [{"equipment_id": "EQP-01", "kind": "A07", "since": _ts(T0 + timedelta(seconds=PERIOD * 30 - 1))},
            {"equipment_id": "EQP-01", "kind": "A08", "since": _ts(T0 + timedelta(seconds=PERIOD * 36 - 1))},
            {"equipment_id": "EQP-03", "kind": "A07", "since": _ts(T0 + timedelta(seconds=PERIOD * 30 - 1))}]


def fault(eq: str, k: int, svid: int, v: float, sd: float) -> float:
    if eq in ("EQP-01", "EQP-03") and k >= 30 and svid == 2001:
        return v + 8 * sd  # gas: NH3 MFC
    if eq == "EQP-01" and 36 <= k < 46:
        if svid == 1004:
            return v + 7 * sd  # thermal: 온도 제어(PV ↑)
        if svid == 1010:
            return v - 8.75 * sd  # thermal: 출력 ↓
    return v


def cut_off(r: dict) -> bool:
    """EQP-02·EQP-03: 웨이퍼 CUT부터 장비·통신 heartbeat와 trace가 안 온다(수집기 heartbeat는 계속)."""
    eq = r["equipment_id"]
    if eq not in ("EQP-02", "EQP-03") or r["event_ts"] < _ts(T0 + timedelta(seconds=PERIOD * CUT)):
        return False
    return r["record_type"] == "trace" or r.get("hop_kind") in ("equipment", "link")


def make_run(seed: int = 11) -> list[dict]:
    rng = random.Random(seed)
    base = {eq: {s.svid: s.mean + 0.7 * s.sd * rng.gauss(0, 1) for s in SENSORS} for eq in EQS}
    recs: list[dict] = []
    seq = {eq: 0 for eq in EQS}

    def rec(eq, t, **kw):
        seq[eq] += 1
        return {"record_type": kw.pop("record_type"), "collect_id": f"{eq}:{seq[eq]:09d}", "equipment_id": eq,
                "collector_id": "COL-01", "event_ts": _ts(t), "received_ts": _ts(t + timedelta(milliseconds=50)), **kw}

    for i, eq in enumerate(EQS):
        t = T0
        while t < END:
            recs.append(rec(eq, t, record_type="heartbeat", hop_id=eq, hop_kind="equipment", hb_kind="equipment_alive",
                            expected_interval_s=5))
            recs.append(rec(eq, t, record_type="heartbeat", hop_id="COL-01", hop_kind="collector",
                            hb_kind="collector_alive", expected_interval_s=5))
            if int((t - T0).total_seconds()) % 10 == 0:
                recs.append(rec(eq, t, record_type="heartbeat", hop_id=f"LINK-{eq[-2:]}", hop_kind="link",
                                hb_kind="linktest", expected_interval_s=10))
            t += timedelta(seconds=5)
        since = (i * 6) % 25
        for k in range(N):
            w0 = T0 + timedelta(seconds=PERIOD * k)
            noise = {s.svid: s.sd * rng.gauss(0, 1) for s in SENSORS}
            for step, a, b in STEPS:
                for j in range(int((b - a) / 2)):
                    te = w0 + timedelta(seconds=a + 2 * j + 0.5)
                    for s in SENSORS:
                        v = base[eq][s.svid] + s.slope * since + noise[s.svid] + 0.3 * s.sd * rng.gauss(0, 1)
                        if step == "DEP":
                            v = fault(eq, k, s.svid, v, s.sd)
                        recs.append(rec(eq, te, record_type="trace", svid=s.svid, sensor_name=s.name, unit=s.unit,
                                        value=round(v, 4), chamber_id="CH-A", lot_id=f"LOT-{eq[-2:]}",
                                        wafer_id=f"{eq}-W{k:03d}", step_id=step, wafers_since_clean=since,
                                        recipe_id="RCP-SIN-A"))
            since = 0 if since >= 24 else since + 1
    return sorted((r for r in recs if not cut_off(r)), key=lambda r: r["received_ts"])


class Player:
    """수신 시각 ≤ t인 레코드를 적재 시각 t로 넣고 주기마다 tick(t) — 중간에 멈춰 보고 이어서 돈다."""

    def __init__(self, recs, repo, loop, step_s=5.0):
        self.recs, self.repo, self.loop, self.step = recs, repo, loop, timedelta(seconds=step_s)
        self.i, self.t = 0, T0 + self.step

    def until(self, end: datetime) -> None:
        while self.t <= end:
            batch = []
            while self.i < len(self.recs) and self.recs[self.i]["received_ts"] <= _ts(self.t):
                batch.append(self.recs[self.i])
                self.i += 1
            if batch:
                self.repo.load(batch, self.t, "q")
            self.loop.tick(self.t)
            self.t += self.step


def loop_client(repo, loop, s, at):
    app = create_app(s, repo, FixedClock(at))
    app.state.monitor.loop = loop
    return TestClient(app)


@pytest.fixture(scope="module")
def run():
    """(T1 시점 응답, 끝 시점 응답, repo, loop, 레코드). 응답 = {경로: JSON}."""
    recs = make_run()
    repo = FakeRepo()
    s = Settings(judge_loop=True, default_run_id="q", judge_lookback_s=120.0)
    loop = JudgeLoop(FmcData(repo, s), "q", live_state=lambda: list(INJECTED))
    p = Player(recs, repo, loop)
    p.until(T1)
    at1 = snap(loop_client(repo, loop, s, T1))
    p.until(END)
    at_end = snap(loop_client(repo, loop, s, END))
    return at1, at_end, repo, loop, recs


URLS = {"equipment": "/api/fmc/equipment", "summary": "/api/fmc/line/summary", "alerts": "/api/fmc/alerts?limit=1000",
        **{f"judgement/{e}": f"/api/fmc/equipment/{e}/judgement" for e in EQS},
        **{f"path/{e}": f"/api/fmc/equipment/{e}/path" for e in EQS},
        **{f"snapshot/{e}": f"/api/fmc/equipment/{e}/snapshot" for e in EQS}}


def snap(c: TestClient) -> dict:
    out = {}
    for k, u in URLS.items():
        r = c.get(u)
        assert r.status_code == 200, (u, r.text)
        out[k] = r.json()
    return out


def rows_of(repo, eq):
    return [(r["at_ts"], json.loads(r["message"])["group"], r["to_state"]) for r in repo.alert_rows
            if r["hop_id"] == VALUE_HOP and r["equipment_id"] == eq]


def by_eq(resp):
    return {i["equipment_id"]: i for i in resp["equipment"]["items"]}


# ---------- 값 이상 두 계통 ----------
def test_한_장비_두_계통이면_이상2개_전이행2개_시작시각2개(run):
    at1, _, repo, _, _ = run
    j = at1["judgement/EQP-01"]
    assert sorted(a["group"] for a in j["anomalies"]) == ["gas", "thermal"]
    zs = [max(abs(x["z"]) for x in a["sensors"]) for a in j["anomalies"]]
    assert zs == sorted(zs, reverse=True)  # 심한 순
    first = j["anomalies"][0]
    assert (j["rule"], j["classification"], j["sensors"], j["recommended_action"]) == \
        (first["rule"], first["classification"], first["sensors"], first["recommended_action"])  # 맨 앞 = 단일 필드
    by = {a["group"]: a for a in j["anomalies"]}
    assert by["gas"]["classification"]["code"] == "part_mfc" and by["gas"]["sensor"] == "NH3_FLOW"
    assert by["thermal"]["classification"]["code"] == "temp_ctrl" and {x["name"] for x in by["thermal"]["sensors"]} == \
        {"HTR_PV", "HTR_OUT"}
    assert by["gas"]["since"] < by["thermal"]["since"]  # gas가 먼저(웨이퍼 30), thermal은 36
    for a in j["anomalies"]:
        assert a["affected_wafers"] and all(w.startswith("EQP-01-W") for w in a["affected_wafers"])
        assert len(a["affected_wafers"]) <= 50
    # ops.alert: 계통마다 ok → anomaly 1행씩(같은 장비 2행), hop_id VALUE
    rows = [r for r in rows_of(repo, "EQP-01") if r[0] <= T1]
    assert sorted((g, st) for _, g, st in rows) == [("gas", "anomaly"), ("thermal", "anomaly")]
    since = {g: t for t, g, st in rows}
    assert by["gas"]["since"] == since["gas"].isoformat(timespec="milliseconds").replace("+00:00", "Z")
    assert since["gas"] < since["thermal"]


def test_장비행_states와_value_anomalies_스냅숏_이름표(run):
    at1, _, _, _, _ = run
    row = by_eq(at1)["EQP-01"]
    assert row["state"] == "anomaly" and row["states"] == ["anomaly"] and row["value_alarm"] is True
    assert sorted(b["group"] for b in row["value_anomalies"]) == ["gas", "thermal"]
    assert all({"group", "label", "svid", "sensor", "z", "since"} <= set(b) for b in row["value_anomalies"])
    assert [b["group"] for b in row["value_anomalies"]] == [a["group"] for a in at1["judgement/EQP-01"]["anomalies"]]
    sens = {x["sensor_name"]: x["state"] for x in at1["snapshot/EQP-01"]["sensors"]}
    assert sens["NH3_FLOW"] == sens["HTR_PV"] == sens["HTR_OUT"] == "anomaly"
    assert sens["HF_VRMS"] == "normal" and sens["SPOES_N367"] == "normal"
    assert by_eq(at1)["EQP-04"]["states"] == ["normal"] and by_eq(at1)["EQP-04"]["value_anomalies"] == []


def test_한_계통이_복귀해도_다른_계통은_그대로(run):
    _, end, repo, loop, _ = run
    rows = rows_of(repo, "EQP-01")
    assert [(g, st) for _, g, st in rows if g == "thermal"] == [("thermal", "anomaly"), ("thermal", "ok")]
    assert [(g, st) for _, g, st in rows if g == "gas"] == [("gas", "anomaly")]
    assert [a["group"] for a in end["judgement/EQP-01"]["anomalies"]] == ["gas"]
    assert [b["group"] for b in by_eq(end)["EQP-01"]["value_anomalies"]] == ["gas"]
    sens = {x["sensor_name"]: x["state"] for x in end["snapshot/EQP-01"]["sensors"]}
    assert sens["NH3_FLOW"] == "anomaly" and sens["HTR_PV"] == sens["HTR_OUT"] == "normal"
    # 알람 API: value_anomaly.group이 채워지고 복귀 행 문장에 계통이 붙는다
    val = [a for a in end["alerts"]["items"] if a["kind"] == "value" and a["equipment_id"] == "EQP-01"]
    assert {a["value_anomaly"]["group"] for a in val if a["to_state"] == "anomaly"} == {"gas", "thermal"}
    assert any(a["to_state"] == "ok" and "(히터)" in a["message"] for a in val)
    # 루프 메모리 상태(하위 호환 state 속성)
    assert loop.values["EQP-01"].state == "anomaly" and loop.values["EQP-01"].groups["thermal"].state == "ok"


def test_KPI_알람웨이퍼는_계통_중_하나라도(run):
    _, _, _, loop, _ = run
    flags = {eq: loop.wafer_marks(eq)[0] for eq in EQS}
    assert loop.k.alarms == sum(len(f) for f in flags.values())  # 웨이퍼 1매 = 알람 1건(계통이 둘이어도)
    both = [f for w, f in flags["EQP-01"].items() if 36 <= int(w[-3:]) < 46]
    assert both and all({GROUP_OF[v] for v in f["svids"]} == {"gas", "thermal"} for f in both)
    assert all(f["rules"][2001] for f in both)  # 센서별 규칙(추세 적색 규칙)
    k = loop.kpi()
    assert k["detection_rate"] and k["detection_rate"] > 0.9 and k["fp_rate"] is not None and k["fp_rate"] < 0.05


def test_루프_재시작은_계통별로_상태를_되살린다(run):
    _, _, repo, _, _ = run
    again = JudgeLoop(FmcData(repo, Settings(judge_loop=True, judge_lookback_s=120.0)), "q", live_state=lambda: None)
    again.seed()
    g = again.values["EQP-01"].groups
    assert g["gas"].state == "anomaly" and g["thermal"].state == "ok" and g["gas"].since is not None
    assert [a["group"] for a in again.value_anomalies("EQP-01")] == ["gas"]


# ---------- 경로 이상 여러 구간 · 끊김 + 값 이상 ----------
def test_경로_faults는_ok아닌_구간_전부_경로순서(run):
    _, end, _, _, _ = run
    p = end["path/EQP-02"]
    assert [(f["hop_id"], f["cause"]) for f in p["faults"]] == [("EQP-02", False), ("LINK-02", True)]
    eqf, link = p["faults"]
    assert eqf["state"] == "unknown" and eqf["note"] == "확인 불가(상류 끊김)"  # 가렸지만 목록에 남김
    assert link["state"] == "down" and link["note"] is None and link["hop_id"] == p["diagnosis"]["hop_id"]
    hops = {h["hop_id"]: h for h in p["hops"]}
    for f in p["faults"]:
        assert f["since"] is not None and f["since"] > hops[f["hop_id"]]["last_seen"]  # 마지막 수신 + 2 × 주기
    assert by_eq(end)["EQP-02"]["path_faults"] == p["faults"]
    assert end["path/EQP-04"]["faults"] == [] and by_eq(end)["EQP-04"]["path_faults"] == []


def test_끊김과_값이상이_함께면_state는_down_states는_둘다(run):
    _, end, _, _, _ = run
    row = by_eq(end)["EQP-03"]
    assert row["state"] == "down" and row["states"] == ["down", "anomaly"] and row["value_alarm"] is True
    assert [b["group"] for b in row["value_anomalies"]] == ["gas"]  # 끊기기 전 시작한 값 이상은 계속 보인다
    assert len(row["path_faults"]) == 2


def test_라인_faults_total은_계통과_구간의_합(run):
    at1, end, _, _, _ = run
    assert at1["summary"]["faults_total"] == 2 + 1  # T1: EQP-01 gas·thermal + EQP-03 gas
    # 끝: EQP-01 gas 1 + EQP-02 구간 2 + EQP-03 gas 1·구간 2
    assert end["summary"]["faults_total"] == 1 + 2 + 3
    assert end["summary"]["faults_total"] == sum(len(i["value_anomalies"]) + len(i["path_faults"])
                                                 for i in end["equipment"]["items"])


def test_0_3_0_계약_스키마(run):
    if not CONTRACT.exists():
        pytest.skip(f"계약 없음: {CONTRACT}")
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    paths = {"equipment": "/api/fmc/equipment", "summary": "/api/fmc/line/summary", "alerts": "/api/fmc/alerts",
             "judgement": "/api/fmc/equipment/{equipmentId}/judgement", "path": "/api/fmc/equipment/{equipmentId}/path",
             "snapshot": "/api/fmc/equipment/{equipmentId}/snapshot"}
    for resp in run[:2]:
        for k, body in resp.items():
            path = paths[k.split("/")[0]]
            schema = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
            assert not validate(body, schema, spec), (k, validate(body, schema, spec)[:3])


# ---------- 루프 없는 계산 경로 ----------
def test_루프없이도_계통별_anomalies와_복귀(run):
    _, _, _, _, recs = run
    repo = FakeRepo()
    repo.load([r for r in recs if r["received_ts"] <= _ts(T1)], T1, "q")
    s = Settings(default_run_id="q")
    c = TestClient(create_app(s, repo, FixedClock(T1)))
    j = c.get("/api/fmc/equipment/EQP-01/judgement").json()
    assert sorted(a["group"] for a in j["anomalies"]) == ["gas", "thermal"]
    assert j["anomalies"][0]["rule"] == j["rule"] and all(a["since"] and a["affected_wafers"] for a in j["anomalies"])
    row = next(i for i in c.get("/api/fmc/equipment").json()["items"] if i["equipment_id"] == "EQP-01")
    assert row["states"] == ["anomaly"] and len(row["value_anomalies"]) == 2
    assert c.get("/api/fmc/line/summary").json()["faults_total"] == 3
    sens = {x["sensor_name"]: x["state"] for x in c.get("/api/fmc/equipment/EQP-01/snapshot").json()["sensors"]}
    assert sens["NH3_FLOW"] == sens["HTR_PV"] == sens["HTR_OUT"] == "anomaly"
    repo.load([r for r in recs if r["received_ts"] > _ts(T1)], END, "q")
    c = TestClient(create_app(s, repo, FixedClock(END)))
    assert [a["group"] for a in c.get("/api/fmc/equipment/EQP-01/judgement").json()["anomalies"]] == ["gas"]


# ---------- 0.2.0 행(group 없음) 호환 ----------
def test_0_2_0_VALUE_행은_대표센서_계통으로_본다():
    t = T0
    legacy = {**value_alert_row(t, "EQP-01", "anomaly", {"equipment_id": "EQP-01", "classification": {"label": "x"},
                                                         "sensor": "NH3_FLOW", "svid": 2001, "value": 1, "expected": 0,
                                                         "rule": "sigma5_single", "recommended_action": "a"})}
    legacy["message"] = json.dumps({"kind": "value", "text": "옛 행", "items": json.loads(legacy["message"])["items"]})
    newer_ok = value_alert_row(t + timedelta(seconds=30), "EQP-01", "ok", None, "gas")
    thermal = value_alert_row(t + timedelta(seconds=10), "EQP-01", "anomaly",
                              {"classification": {"label": "y"}, "sensor": "HTR_PV", "svid": 1004, "value": 1,
                               "expected": 0, "rule": "ewma", "recommended_action": "b", "group": "thermal"})
    rows = [{**r, "group": None if r is legacy else json.loads(r["message"])["group"]} for r in (legacy, newer_ok, thermal)]
    st = value_states(rows)["EQP-01"]
    assert {g: a["to_state"] for g, a in st.items()} == {"gas": "ok", "thermal": "anomaly"}
    assert value_states([rows[0]])["EQP-01"]["gas"]["to_state"] == "anomaly"
    assert set(GROUPS) == {"rf", "gas", "thermal", "vacuum", "oes"} and set(GROUP_OF) == {s.svid for s in SENSORS}
