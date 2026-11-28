"""W1-P3-06 K 폴링 성능 — 메모리 경로 입력(path_store)·스냅숏 재사용·요청 합치기·연결 풀·표시(확인 불가)·KPI 정답 이력.

핵심: 캐시·증분 결과 = 캐시 없는 계산(PgRepo.path_input과 같은 뜻의 FakeRepo.path_input → judge_path) — 같은 데이터에서.
데이터: 시뮬레이터 정본 샘플(경로 장애 3종: COL-01 70~125초, EQP-07 100~160초, LINK-03 240~300초 + 값 이상 A08 등).
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.judge_loop import JudgeLoop
from fmc_data.loader import SimRun, parse_ts
from fmc_data.main import create_app
from fmc_data.path_store import NEED_DB, RunPathStore
from fmc_data.repo import PgRepo
from fmc_data.service import UPSTREAM_NOTE, FmcData
from fmc_data.value_judge import Wafer
from tests.fakes import FakeRepo, FixedClock


class Clock:
    """바꿀 수 있는 시계(같은 앱·같은 메모리 저장소로 시간을 앞으로 돌린다)."""

    def __init__(self, t):
        self.t = t

    def __call__(self, _rid):
        return self.t


def _uncached(svc: FmcData, rid: str, t: datetime) -> dict:
    return {eq: svc.path_result(rid, eq, t) for eq in svc.repo.equipment_ids(rid)}


def test_증분_적재_중_주기마다_스냅숏이_캐시없는_계산과_같다(sample_dir):
    """적재 Job 순서로 5초마다 행을 넣고(적재 시각 = t), 같은 저장소로 스냅숏(새 행만 읽기)을 만들어 DB 경로와 비교."""
    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    svc = FmcData(repo, Settings(snapshot_ttl_s=0))
    i, n, t, steps = 0, len(sim.records), sim.start + timedelta(seconds=5), 0
    while t <= sim.end + timedelta(seconds=60):
        batch = []
        while i < n and parse_ts(sim.records[i]["received_ts"]) <= t:
            batch.append(sim.records[i])
            i += 1
        if batch:
            repo.load(batch, t, "s")
        snap = svc.path_snapshot("s", t)
        assert snap.results == _uncached(svc, "s", t), f"t={t}"
        # 판정 시각이 격자 위가 아닐 때(벽시계)도
        t2 = t + timedelta(seconds=2.3)
        assert svc.path_snapshot("s", t2).results == _uncached(svc, "s", t2)
        t += timedelta(seconds=5)
        steps += 1
    st = svc._stores["s"]
    assert steps > 80 and st.syncs == 1 and st.refreshes >= 2 * steps - 1  # 처음 1번만 전체, 그 뒤는 새 행만


def test_한꺼번에_적재된_데이터에서_시각마다_같다(replayed):
    sim, repo, _ = replayed
    for sec in (0, 40, 75, 100, 130, 200, 250, 270, 295, 330, 415, 470):
        t = sim.start + timedelta(seconds=sec)
        svc = FmcData(repo, Settings())
        assert svc.path_snapshot("sample", t).results == _uncached(svc, "sample", t), sec


def test_접은_구간이_필요하면_DB경로로_같은_결과(replayed):
    """판정 창보다 오래된 행은 요약으로 접는다. 접은 뒤 그보다 앞 시각을 물으면 NEED_DB → DB 경로(path_input)."""
    sim, repo, _ = replayed
    s = Settings(judge_window_s=60, snapshot_ttl_s=0)
    svc = FmcData(repo, s)
    late = sim.end
    svc.path_snapshot("sample", late)
    st = svc._stores["sample"]
    assert st.fold_at > sim.start  # 판정 창 60초 + 여유 → 앞쪽 행은 접힘
    early = sim.start + timedelta(seconds=90)  # 판정 창 시작(25초) < 접은 시각(415 − 365 = 50초)
    start = early - timedelta(seconds=s.judge_window_s + s.step_s)
    assert st.build("EQP-03", start, early, repo.run_anchor("sample")) is NEED_DB
    assert svc.path_snapshot("sample", early).results == _uncached(svc, "sample", early)
    assert svc.path_snapshot("sample", late).results == _uncached(svc, "sample", late)


def test_겹쳐_읽은_행은_중복되지_않는다(replayed):
    """새 행 읽기는 30초 겹쳐 읽는다 — 집합이라 여러 번 새로 고쳐도 행 수가 같다."""
    sim, repo, _ = replayed
    st = RunPathStore(repo, "sample", keep_s=7200)
    st.refresh(sim.end)
    before = st.stats()
    for _ in range(3):
        st.refresh(sim.end)
    assert st.stats()["hb_rows"] == before["hb_rows"] and st.stats()["stage_rows"] == before["stage_rows"]


# ---------- 스냅숏 재사용(TTL)·무효화·요청 합치기 ----------
def test_TTL_안에서는_재사용하고_지나면_다시_계산(replayed):
    sim, repo, _ = replayed
    clock = Clock(sim.start + timedelta(seconds=200))
    svc = FmcData(repo, Settings(snapshot_ttl_s=5), clock)
    a = svc.path_snapshot("sample")
    clock.t += timedelta(seconds=3)
    assert svc.path_snapshot("sample") is a and svc.snap_builds == 1  # 판정 시각 차 3초 ≤ 5초
    clock.t += timedelta(seconds=3)
    b = svc.path_snapshot("sample")  # 6초 > TTL → 새로
    assert b is not a and svc.snap_builds == 2 and b.t == clock.t
    assert b.results == _uncached(svc, "sample", clock.t)


def test_TTL_0이면_요청마다_계산(replayed):
    sim, repo, _ = replayed
    svc = FmcData(repo, Settings(snapshot_ttl_s=0), FixedClock(sim.end))
    svc.path_snapshot("sample")
    svc.path_snapshot("sample")
    assert svc.snap_builds == 2


def test_만든_지_TTL이_지나면_같은_판정시각이어도_다시_계산(replayed, monkeypatch):
    sim, repo, _ = replayed
    svc = FmcData(repo, Settings(snapshot_ttl_s=5), FixedClock(sim.end))
    a = svc.path_snapshot("sample")
    import fmc_data.service as service

    real = time.monotonic
    monkeypatch.setattr(service.time, "monotonic", lambda: real() + 6)
    assert svc.path_snapshot("sample") is not a and svc.snap_builds == 2


def test_동시_요청은_한_번만_계산한다(replayed, monkeypatch):
    sim, repo, _ = replayed
    svc = FmcData(repo, Settings(snapshot_ttl_s=5), FixedClock(sim.end))
    real = svc._build_snapshot

    def slow(rid, t):
        time.sleep(0.2)
        return real(rid, t)

    monkeypatch.setattr(svc, "_build_snapshot", slow)
    got = []
    ths = [threading.Thread(target=lambda: got.append(svc.path_snapshot("sample"))) for _ in range(8)]
    [x.start() for x in ths]
    [x.join() for x in ths]
    assert svc.snap_builds == 1 and len({id(g) for g in got}) == 1


def test_화면_조회는_스냅숏_하나로_라인현황_장비_경로_스냅숏이_같은_시각(replayed):
    sim, repo, _ = replayed
    clock = Clock(sim.start + timedelta(seconds=295))
    app = create_app(Settings(snapshot_ttl_s=5), repo, clock)
    c = TestClient(app)
    s1 = c.get("/api/fmc/line/summary").json()
    clock.t += timedelta(seconds=2)  # TTL 안 — 같은 스냅숏
    eq = c.get("/api/fmc/equipment").json()
    p = c.get("/api/fmc/equipment/EQP-03/path").json()
    sn = c.get("/api/fmc/equipment/EQP-03/snapshot").json()
    assert s1["as_of"] == eq["as_of"] == p["as_of"] == sn["as_of"]
    assert app.state.svc.snap_builds == 1
    assert sn["state"] == next(i["state"] for i in eq["items"] if i["equipment_id"] == "EQP-03") == "down"


def test_TTTM은_설정을_바꾸면_바로_다시_계산(replayed):
    sim, repo, _ = replayed
    app = create_app(Settings(snapshot_ttl_s=5), repo, FixedClock(sim.end))
    c = TestClient(app)
    mon = app.state.monitor
    calls = []
    real = mon._tttm_compute
    mon._tttm_compute = lambda *a: calls.append(1) or real(*a)
    a = c.get("/api/fmc/tttm", params={"svid": 1010}).json()
    assert c.get("/api/fmc/tttm", params={"svid": 1010}).json() == a and len(calls) == 1  # TTL 안 재사용
    c.put("/api/fmc/preprocess/config", json={"settle_s": 4.5})
    c.get("/api/fmc/tttm", params={"svid": 1010})
    assert len(calls) == 2  # 전처리 설정 키가 바뀜 → 다시 계산(FMC-F010-AC3)
    fresh = create_app(Settings(snapshot_ttl_s=0), repo, FixedClock(sim.end))
    fresh.state.monitor.store.put({"settle_s": 4.5})
    assert TestClient(fresh).get("/api/fmc/tttm", params={"svid": 1010}).json() == \
        c.get("/api/fmc/tttm", params={"svid": 1010}).json()  # 캐시 결과 = 캐시 없는 계산


# ---------- 경로 장애가 나면 설비 상태가 바뀐다(기록 데이터, 같은 앱·같은 메모리 저장소) ----------
def test_LINK_끊김_전후_장비상태가_바뀌고_설비쪽_구간은_확인불가(replayed):
    sim, repo, _ = replayed
    clock = Clock(sim.start + timedelta(seconds=200))
    c = TestClient(create_app(Settings(snapshot_ttl_s=5), repo, clock))

    def state(eq="EQP-03"):
        return next(i for i in c.get("/api/fmc/equipment").json()["items"] if i["equipment_id"] == eq)

    before = state()
    assert before["diagnosis"]["hop_id"] is None and before["state"] not in ("down", "delayed")  # 값 판정(anomaly)은 별개
    clock.t = sim.start + timedelta(seconds=295)  # LINK-03 240~300초 끊김
    row = state()
    assert row["state"] == "down" and row["diagnosis"]["hop_id"] == "LINK-03" and row["worst_state"] == "down"
    hops = {h["hop_id"]: h for h in c.get("/api/fmc/equipment/EQP-03/path").json()["hops"]}
    assert hops["LINK-03"]["state"] == "down" and hops["LINK-03"]["note"] is None  # 원인 구간은 그대로
    assert hops["EQP-03"]["state"] == "unknown" and hops["EQP-03"]["note"] == UPSTREAM_NOTE  # 설비 PC — 판단 불가
    assert hops["COL-01"]["state"] == "ok"
    assert {s["state"] for s in c.get("/api/fmc/equipment/EQP-03/snapshot").json()["sensors"]} == {"missing"}
    clock.t = sim.start + timedelta(seconds=330)  # 복구
    assert state()["diagnosis"]["hop_id"] is None and state()["state"] != "down"


def test_수집기가_원인이면_장비PC_통신_모두_확인불가(replayed):
    sim, repo, _ = replayed
    c = TestClient(create_app(Settings(), repo, FixedClock(sim.start + timedelta(seconds=100))))
    p = c.get("/api/fmc/equipment/EQP-03/path").json()
    assert p["diagnosis"]["hop_id"] == "COL-01"
    by = {h["hop_id"]: h for h in p["hops"]}
    assert by["COL-01"]["state"] in ("delayed", "down") and by["COL-01"]["note"] is None
    assert all(by[h]["state"] == "unknown" and by[h]["note"] == UPSTREAM_NOTE for h in ("EQP-03", "LINK-03")
               if by[h]["last_seen"] is not None)


def test_장비PC가_원인이면_가릴_구간이_없다(replayed):
    sim, repo, _ = replayed
    c = TestClient(create_app(Settings(), repo, FixedClock(sim.start + timedelta(seconds=130))))
    p = c.get("/api/fmc/equipment/EQP-07/path").json()
    assert p["diagnosis"]["hop_id"] == "EQP-07"
    assert all(h["note"] is None for h in p["hops"])


# ---------- 장비 스냅숏 ----------
def test_장비스냅숏_값이상_센서와_기대값(replayed):
    sim, repo, _ = replayed
    # 290초: A04 통신 지연(200~260초, +15초)이 풀린 뒤. 250초는 이제 늦게 도착 규칙(2026-11-28)으로 장비 상태가 delayed(> anomaly)
    c = TestClient(create_app(Settings(), repo, FixedClock(sim.start + timedelta(seconds=290))))
    b = c.get("/api/fmc/equipment/EQP-07/snapshot").json()
    assert b["state"] == "anomaly" and {"wafer_id", "lot_id", "step_id"} <= set(b) and b["simulated"] is True
    by = {s["svid"]: s for s in b["sensors"]}
    assert by[2001]["state"] == "anomaly" and by[2001]["sensor_name"] == "NH3_FLOW"  # A08 MFC 드리프트
    assert by[2001]["expected"] == pytest.approx(80.0)  # NH3 기울기 0 — 공칭 평균(루프 기준선 없음)
    assert by[1010]["expected"] == pytest.approx(40.0 + 0.4 * (b["wafers_since_clean"] or 0))  # 기울기 × 세정 후 매수
    assert all(s["state"] in ("normal", "anomaly", "missing") for s in b["sensors"])
    assert c.get("/api/fmc/equipment/EQP-99/snapshot").status_code == 404


# ---------- KPI 정답 이력(주입 해제 뒤 판정된 주입 웨이퍼는 오경보가 아님) ----------
def test_KPI_해제된_주입도_정답_이상으로_센다():
    loop = JudgeLoop(FmcData(FakeRepo(), Settings()), "live")
    t = datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)
    inj = [{"equipment_id": "EQP-05", "kind": "A06", "since": "2026-11-27T12:00:00.000Z"}]
    loop._track(inj, t + timedelta(seconds=5))
    loop._track(inj, t + timedelta(seconds=60))  # 마지막으로 켜져 있던 주기
    loop._track([], t + timedelta(seconds=65))  # 해제를 본 주기

    def w(sec):
        return Wafer("W", "CH-A", 1, t + timedelta(seconds=sec))

    assert loop._truth("EQP-05", w(-10), []) is False  # 주입 전
    assert loop._truth("EQP-05", w(30), []) is True  # 주입 중 시작 — 해제 뒤에 판정돼도 이상
    assert loop._truth("EQP-05", w(62), []) is None  # 해제 시각 근처(모름)
    assert loop._truth("EQP-05", w(80), []) is None  # 해제 뒤 30초 꼬리(EWMA)
    assert loop._truth("EQP-05", w(100), []) is False  # 해제 뒤 정상
    assert loop._truth("EQP-01", w(30), []) is False  # 다른 장비


def test_KPI_오경보율_정의_정답아는_판정웨이퍼_분모():
    from fmc_data.judge_loop import Kpi

    loop = JudgeLoop(FmcData(FakeRepo(), Settings()), "live")
    loop.k = Kpi(judged=110, alarms=12, normal=90, false_alarms=1, abnormal=10, unknown=10)
    k = loop.kpi()
    assert k["fp_rate"] == round(1 / 100, 4) and k["unknown_truth_wafers"] == 10
    # 탐지율은 웨이퍼가 아니라 주입 건으로 센다(W1-P3-06 R) — 건이 없으면 null
    assert k["detection_rate"] is None and k["injected_events"] == 0 and k["detect_delay_wafers_p50"] is None


def test_정상_운전만이면_판정루프_오경보_0(sample_dir):
    """값 이상 주입 없는 구간만(샘플은 70초부터 장애) — 지금 기본값(기준선 25매는 샘플에 너무 많아 4매)으로 오경보 0."""
    from tests.test_judge_loop import play

    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    loop = JudgeLoop(FmcData(repo, Settings(judge_loop=True, loop_baseline_wafers=4)), "sample", live_state=lambda: [])
    play(sim, repo, loop, until=sim.start + timedelta(seconds=69))
    assert loop.k.false_alarms == 0


# ---------- 연결 풀 ----------
class _Conn:
    def __init__(self, gauge):
        self.gauge, self.closed, self.broken = gauge, False, False

    def execute(self, *_a):
        with self.gauge["lock"]:
            self.gauge["now"] += 1
            self.gauge["max"] = max(self.gauge["max"], self.gauge["now"])
        time.sleep(0.02)
        with self.gauge["lock"]:
            self.gauge["now"] -= 1
        return self

    def fetchall(self):
        return [(1,)]


def test_풀_크기보다_많이_동시에_조회하지_않는다():
    gauge = {"lock": threading.Lock(), "now": 0, "max": 0, "conns": 0}
    repo = PgRepo("postgresql://x@127.0.0.1:1/x", pool_max=3)

    def conn(autocommit=True):
        gauge["conns"] += 1
        return _Conn(gauge)

    repo._conn = conn
    ths = [threading.Thread(target=lambda: [repo._q("SELECT 1") for _ in range(5)]) for _ in range(12)]
    [x.start() for x in ths]
    [x.join() for x in ths]
    assert gauge["max"] <= 3 and gauge["conns"] <= 3


def test_연결_옵션_statement_timeout_application_name(monkeypatch):
    seen = {}
    import psycopg

    def fake_connect(dsn, **kw):
        seen.update(kw)
        return _Conn({"lock": threading.Lock(), "now": 0, "max": 0})

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    PgRepo("postgresql://x@127.0.0.1:1/x", pool_max=2, statement_timeout_ms=1234)._q("SELECT 1")
    assert seen["options"] == "-c statement_timeout=1234" and seen["application_name"] == "fmc-data"


# ---------- 값 이상 지연(FMC-F008-AC5) — 기록 데이터, 루프 주기 5초·settle 2초(지금 기본값) ----------
def test_값이상_알람은_DEP_끝_수신_뒤_주기_더하기_settle_안에(sample_dir):
    """웨이퍼 DEP 마지막 표본 수신 → 알람 행 시각 ≤ 주기(5) + settle(2) + 적재 간격 여유(1)초. 15초·5초 설정이면 약 18초였다."""
    import json

    from tests.test_judge_loop import A08, play

    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    s = Settings(judge_loop=True, default_run_id="sample", loop_baseline_wafers=4)
    assert (s.judge_period_s, s.wafer_settle_s) == (5.0, 2.0)
    loop = JudgeLoop(FmcData(repo, s), "sample", live_state=lambda: A08)
    play(sim, repo, loop, step_s=s.judge_period_s)
    firsts = [a for a in repo.alert_rows if a["hop_id"] == "VALUE" and a["to_state"] == "anomaly"]
    assert firsts
    for a in firsts:
        wid = json.loads(a["message"])["items"]["wafer_id"]
        rcv = max(parse_ts(r["received_ts"]) for r in sim.records
                  if r["record_type"] == "trace" and r.get("wafer_id") == wid and r.get("step_id") == "DEP")
        lag = (a["at_ts"] - rcv).total_seconds()
        assert 0 <= lag <= s.judge_period_s + s.wafer_settle_s + 1, (a["equipment_id"], wid, lag)
