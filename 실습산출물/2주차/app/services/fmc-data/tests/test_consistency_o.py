"""W1-P3-06 O 정합성 — 판정 루프 ↔ 추세(/trend)·설비 비교(/tttm)·경로 진단 문장.

합성 실행(fmc-live와 같은 모양: 웨이퍼 15초, 센서 0.5 Hz, 장비 기준선 = 공칭 평균 + 0.7σ × N(0,1), 세정 25매 주기, 장비마다
세정 위치가 다름)을 가짜 저장소에 시간 순서로 적재하며 판정 루프를 돌린다(tests/test_judge_loop.play와 같은 방식).
  · 루프가 알람 낸 웨이퍼는 /trend에서 같은 센서에 적색(flagged)이어야 한다 — 배너·행은 적색인데 그래프 '이탈 0매'였던 결함.
  · 정상 운전만이면 /trend 적색 0, /tttm 매칭 점검 0(세정 위치 차이로 HTR_OUT 등이 수 σ 나던 결함).
  · 기준선에 앞선 이상 웨이퍼가 섞여 있어도(보존 창 앞쪽 A06) 추세 띠가 넓어지지 않는다.
"""

from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.judge_loop import JudgeLoop
from fmc_data.main import create_app
from fmc_data.service import FmcData
from fmc_data.value_model import SENSORS, SV
from tests.fakes import FakeRepo, FixedClock

T0 = datetime(2026, 11, 27, 5, 0, 0, tzinfo=timezone.utc)
PERIOD = 15.0
STEPS = (("STABILIZE", 0.0, 3.0), ("DEP", 3.0, 11.0), ("PURGE", 11.0, 13.0), ("PUMP", 13.0, 15.0))


def _ts(t: datetime) -> str:
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def make_run(eqs: list[str], wafers: int, seed: int = 7, offsets: dict | None = None,
             faults: list[tuple[str, int, int]] | None = None) -> list[dict]:
    """합성 레코드(수신 시각 순). faults = [(장비, 시작 웨이퍼 번호, 끝 웨이퍼 번호)] — A06 모양(OES 첫 매 −6σ, 매마다 4.5 % 더 줄어듦)."""
    rng = random.Random(seed)
    base = {eq: {s.svid: s.mean + 0.7 * s.sd * rng.gauss(0, 1) for s in SENSORS} for eq in eqs}
    for (eq, svid), k in (offsets or {}).items():
        base[eq][svid] += k * SV[svid].sd
    recs: list[dict] = []
    seq = {eq: 0 for eq in eqs}

    def rec(eq, t, **kw):
        seq[eq] += 1
        return {"record_type": kw.pop("record_type"), "collect_id": f"{eq}:{seq[eq]:09d}", "equipment_id": eq,
                "collector_id": "COL-01", "event_ts": _ts(t), "received_ts": _ts(t + timedelta(milliseconds=50)), **kw}

    end = T0 + timedelta(seconds=PERIOD * wafers)
    for i, eq in enumerate(eqs):
        t = T0
        while t < end:  # heartbeat: 장비·수집기 5초, 통신 10초
            recs.append(rec(eq, t, record_type="heartbeat", hop_id=eq, hop_kind="equipment", hb_kind="equipment_alive",
                            expected_interval_s=5))
            recs.append(rec(eq, t, record_type="heartbeat", hop_id="COL-01", hop_kind="collector",
                            hb_kind="collector_alive", expected_interval_s=5))
            if int((t - T0).total_seconds()) % 10 == 0:
                recs.append(rec(eq, t, record_type="heartbeat", hop_id=f"LINK-{eq[-2:]}", hop_kind="link",
                                hb_kind="linktest", expected_interval_s=10))
            t += timedelta(seconds=5)
        since = (i * 6) % 25
        for k in range(wafers):
            w0 = T0 + timedelta(seconds=PERIOD * k)
            noise = {s.svid: s.sd * rng.gauss(0, 1) for s in SENSORS}
            hit = next((f for f in faults or [] if f[0] == eq and f[1] <= k < f[2]), None)
            bad = hit is not None
            n_bad = k - hit[1] if bad else 0
            for step, a, b in STEPS:
                for j in range(int((b - a) / 2)):
                    te = w0 + timedelta(seconds=a + 2 * j + 0.5)
                    for s in SENSORS:
                        v = base[eq][s.svid] + s.slope * since + noise[s.svid] + 0.3 * s.sd * rng.gauss(0, 1)
                        if bad and s.svid == 9701:
                            v = v - 6 * s.sd if n_bad == 0 else v * max(0.55, 1 - 0.045 * (n_bad + 1))
                        recs.append(rec(eq, te, record_type="trace", svid=s.svid, sensor_name=s.name, unit=s.unit,
                                        value=round(v, 4), chamber_id="CH-A", lot_id=f"LOT-{eq[-2:]}",
                                        wafer_id=f"{eq}-W{k:03d}", step_id=step, wafers_since_clean=since,
                                        recipe_id="RCP-SIN-A"))
            since = 0 if since >= 24 else since + 1
    return sorted(recs, key=lambda r: r["received_ts"])


def play(recs: list[dict], repo: FakeRepo, loop: JudgeLoop, until: datetime, step_s: float = 15.0) -> None:
    i, t = 0, T0 + timedelta(seconds=step_s)
    while t <= until:
        batch = []
        while i < len(recs) and recs[i]["received_ts"] <= _ts(t):
            batch.append(recs[i])
            i += 1
        if batch:
            repo.load(batch, t, "o")
        loop.tick(t)
        t += timedelta(seconds=step_s)


def build(eqs, wafers, faults=None, offsets=None, injected=None):
    repo = FakeRepo()
    s = Settings(judge_loop=True, default_run_id="o", judge_lookback_s=120.0)
    loop = JudgeLoop(FmcData(repo, s), "o", live_state=lambda: list(injected or []))
    end = T0 + timedelta(seconds=PERIOD * wafers)
    play(make_run(eqs, wafers, faults=faults, offsets=offsets), repo, loop, end)
    app = create_app(s, repo, FixedClock(end))
    app.state.monitor.loop = loop
    return TestClient(app), loop


def trend(c: TestClient, eq: str, svid: int) -> dict:
    return c.get(f"/api/fmc/equipment/{eq}/trend", params={"svid": svid, "wafers": 100, "run_id": "o"}).json()


@pytest.fixture(scope="module")
def a06():
    # EQP-02: 웨이퍼 10~13에 지난 이상(보존 창 앞쪽 — 기준선 후보 안, 루프는 모름), 50~59에 지금 이상(주입 정답으로 알려 줌)
    since = _ts(T0 + timedelta(seconds=PERIOD * 50 - 1))
    return build(["EQP-01", "EQP-02", "EQP-03", "EQP-04"], 70, faults=[("EQP-02", 10, 14), ("EQP-02", 50, 60)],
                 injected=[{"equipment_id": "EQP-02", "kind": "A06", "since": since}])


def test_루프가_알람낸_웨이퍼는_추세에서_같은_센서로_적색(a06):
    c, loop = a06
    flags, skip = loop.wafer_marks("EQP-02")
    now_alarms = {w: f for w, f in flags.items() if int(w[-3:]) >= 50}
    assert now_alarms, "지금 이상(웨이퍼 50~59)에 루프 알람이 있어야 한다"
    for eq in ("EQP-01", "EQP-02", "EQP-03", "EQP-04"):
        fl, _ = loop.wafer_marks(eq)
        for svid in {sv for f in fl.values() for sv in f["svids"]}:
            pts = {p["wafer_id"]: p for p in trend(c, eq, svid)["points"]}
            for w, f in fl.items():
                if svid in f["svids"] and w in pts:
                    assert pts[w]["flagged"] and pts[w]["rule"], (eq, svid, w, pts[w])
    # 지금 A06 웨이퍼는 추세 자체 규칙(5σ 1매)으로도 적색 — 기준선이 지난 A06 웨이퍼에 끌려가지 않았다
    b = trend(c, "EQP-02", 9701)
    assert b["baseline"]["sigma"] < 2 * SV[9701].sd and b["baseline"]["learned_from_wafers"] == 25
    assert not any(int(p["wafer_id"][-3:]) in range(10, 14) for p in b["baseline_points"])
    first = next(p for p in b["points"] if p["wafer_id"] == "EQP-02-W050")
    assert first["flagged"] and first["rule"] == "sigma5_single" and first["z"] <= -5
    # 지난 이상 웨이퍼(10~13)도 추세에 남아 있으면 적색, 정상 장비는 적색 0
    for eq in ("EQP-01", "EQP-03", "EQP-04"):
        assert not loop.wafer_marks(eq)[0]
        assert not [p for p in trend(c, eq, 9701)["points"] if p["flagged"]]


def test_루프_기준선도_지난_이상_웨이퍼를_뺀다(a06):
    _, loop = a06
    _, skip = loop.wafer_marks("EQP-02")
    assert {f"EQP-02-W{k:03d}" for k in range(10, 14)} <= skip  # 처음 50매 후보에서 걸러진 지난 A06 웨이퍼
    base = loop.values["EQP-02"].base
    assert abs(base[9701] - loop.values["EQP-01"].base[9701]) < 5 * SV[9701].sd


@pytest.fixture(scope="module")
def normal():
    # 정상 운전만 8대, 세정 위치가 장비마다 다름(0·6·12·…). 공칭 기울기 큰 HTR_OUT(+0.4 %/매)·HF_VRMS가 위치 차이로 벌어진다
    eqs = [f"EQP-0{i}" for i in range(1, 9)]
    return build(eqs, 60)


def test_정상_운전이면_추세_적색0_루프알람0(normal):
    c, loop = normal
    for eq in [f"EQP-0{i}" for i in range(1, 9)]:
        assert loop.wafer_marks(eq)[0] == {}
        for s in SENSORS:
            b = trend(c, eq, s.svid)
            assert b["baseline"] is not None and not [p["wafer_id"] for p in b["points"] if p["flagged"]], (eq, s.name)


def test_정상_운전이면_TTTM_매칭점검0(normal):
    c, _ = normal
    for s in SENSORS:
        b = c.get("/api/fmc/tttm", params={"svid": s.svid, "run_id": "o"}).json()
        assert b["rule"] == {"k_sigma": 3.0, "min_wafers": 10, "min_equipment": 3}
        flagged = [(i["equipment_id"], i["delta_sigma"]) for i in b["items"] if i["matching_check"]]
        assert flagged == [], (s.name, flagged)
        assert all(abs(i["delta_sigma"]) < 3 for i in b["items"])
    htr = c.get("/api/fmc/tttm", params={"svid": 1010, "run_id": "o"}).json()
    assert htr["slope_per_wafer"] == pytest.approx(SV[1010].slope, abs=0.05)  # 세정 후 매수 보정 기울기를 배웠다


def test_TTTM_실제_장비차는_매칭점검():
    # 시뮬레이터 live.yaml과 같은 설비 비교 시연: EQP-05 히터 출력 +4.5σ
    c, _ = build([f"EQP-0{i}" for i in range(1, 9)], 40, offsets={("EQP-05", 1010): 4.5})
    items = {i["equipment_id"]: i for i in c.get("/api/fmc/tttm", params={"svid": 1010, "run_id": "o"}).json()["items"]}
    assert [e for e, i in items.items() if i["matching_check"]] == ["EQP-05"]
    assert items["EQP-05"]["delta_sigma"] >= 3


# ---------- 경로 진단 문장(시뮬레이터 샘플: LINK-03 240~300초 끊김) ----------
def test_진단문장은_KST이고_장비쪽이_끊기면_끊김(replayed):
    sim, repo, _ = replayed

    def diag(sec):
        c = TestClient(create_app(Settings(), repo, FixedClock(sim.start + timedelta(seconds=sec))))
        return c.get("/api/fmc/equipment/EQP-03/path", params={"run_id": "sample"}).json()

    early = diag(255)  # LINK-03 지연, 장비 heartbeat도 아직 지연
    assert early["diagnosis"]["hop_id"] == "LINK-03" and early["diagnosis"]["state"] == "delayed"
    assert "구간 지연" in early["diagnosis"]["message"]
    late = diag(270)  # 장비 heartbeat(5초 × 5) 끊김, 통신 linktest(10초)는 아직 × 5 전 — 판정 정본은 LINK 지연
    d = late["diagnosis"]
    assert d["hop_id"] == "LINK-03" and d["state"] == "down" and "구간 끊김 의심" in d["message"] and "지연" not in d["message"]
    hop = next(h for h in late["hops"] if h["hop_id"] == "LINK-03")
    seen = datetime.fromisoformat(hop["last_seen"].replace("Z", "+00:00")) + timedelta(hours=9)
    assert re.search(r"마지막 수신 (\d\d:\d\d:\d\d)\(KST\)", d["message"]).group(1) == seen.strftime("%H:%M:%S")
    assert "UTC" not in d["message"]
    # 장비 행 상태와 문장이 같은 '끊김'
    c = TestClient(create_app(Settings(), repo, FixedClock(sim.start + timedelta(seconds=270))))
    item = next(i for i in c.get("/api/fmc/equipment", params={"run_id": "sample"}).json()["items"]
                if i["equipment_id"] == "EQP-03")
    assert item["state"] == "down" and item["diagnosis"]["state"] == "down"
    utc = TestClient(create_app(Settings(tz_offset_h=0), repo, FixedClock(sim.start + timedelta(seconds=270))))
    assert "(UTC)" in utc.get("/api/fmc/equipment/EQP-03/path", params={"run_id": "sample"}).json()["diagnosis"]["message"]


def test_요약값_캐시는_캐시없는_계산과_같고_늦게_온_표본이면_다시_계산():
    recs = make_run(["EQP-01", "EQP-02", "EQP-03"], 30)
    cut = T0 + timedelta(seconds=PERIOD * 20)
    # EQP-02 웨이퍼 15의 표본 일부를 늦게(스풀 재전송처럼) 보낸다
    late = [r for r in recs if r.get("wafer_id") == "EQP-02-W015" and r["event_ts"] >= _ts(T0 + timedelta(seconds=PERIOD * 15 + 7))]
    early = [r for r in recs if r["received_ts"] <= _ts(cut) and r not in late]
    repo = FakeRepo()
    repo.load(early, cut, "o")
    s = Settings(default_run_id="o", trend_baseline_wafers=10)
    app = create_app(s, repo, FixedClock(cut))
    c = TestClient(app)
    q = {"svid": 1010, "wafers": 100, "run_id": "o"}
    before = c.get("/api/fmc/equipment/EQP-02/trend", params=q).json()
    c.get("/api/fmc/tttm", params={"svid": 1010, "run_id": "o"})
    end = T0 + timedelta(seconds=PERIOD * 30)
    repo.load([r for r in recs if r not in early], end, "o")
    app.state.monitor.svc._clock = FixedClock(end)
    for path, params in (("/api/fmc/equipment/EQP-02/trend", q), ("/api/fmc/tttm", {"svid": 1010, "run_id": "o"})):
        cached = TestClient(app).get(path, params=params).json()
        fresh = TestClient(create_app(s, repo, FixedClock(end))).get(path, params=params).json()
        assert cached == fresh, path
    after = {p["wafer_id"]: p["value"] for p in cached_trend(app, q)}
    old = {p["wafer_id"]: p["value"] for p in before["points"]}
    assert after["EQP-02-W015"] != old["EQP-02-W015"]  # 늦게 온 표본으로 행 수가 바뀌어 다시 계산
    assert all(after[w] == v for w, v in old.items() if w != "EQP-02-W015" and v is not None)


def cached_trend(app, q):
    return TestClient(app).get("/api/fmc/equipment/EQP-02/trend", params=q).json()["points"]
