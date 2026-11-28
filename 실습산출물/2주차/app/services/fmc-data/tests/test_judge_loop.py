"""벽시계 판정 루프(W1-P3-06 §2) — 샘플을 시간 순서로 적재하며 주기마다 tick(지금 = 그 주기 시각).

· 경로 상태 전이 알람은 적재 Job(loader)이 같은 시각에 남긴 행과 같아야 한다(같은 규칙 — FMC-F001-AC4 5항목).
· 값 이상은 (설비, 센서 계통) 값 상태 전이(ok ↔ anomaly)로 1행씩, anomaly 행에는 7항목(FMC-F008-AC2) — W1-P3-06 Q(0.3.0).
· 재시작하면 ops.alert로 상태를 되살려 같은 전이를 다시 쓰지 않는다.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from fmc_data.alerts import VALUE_HOP
from fmc_data.config import Settings
from fmc_data.judge_loop import JudgeLoop
from fmc_data.loader import SimRun, parse_ts
from fmc_data.main import create_app
from fmc_data.service import FmcData
from fmc_data.value_judge import Wafer, make_result
from fmc_data.value_model import SENSORS, Alarm
from tests.fakes import FakeRepo, FixedClock

SEVEN = ("equipment_id", "classification", "sensor", "value", "expected", "rule", "recommended_action")
A08 = [{"equipment_id": "EQP-07", "kind": "A08", "since": "2026-01-05T00:02:30.000Z"}]


def play(sim: SimRun, repo: FakeRepo, loop: JudgeLoop, step_s=5.0, until=None):
    """loader.run과 같은 적재 순서(수신 시각 ≤ t인 레코드를 적재 시각 t로) + 주기마다 tick(t)."""
    i, n = 0, len(sim.records)
    t = sim.start + timedelta(seconds=step_s)
    end = until or sim.end
    while t <= end:
        batch = []
        while i < n and parse_ts(sim.records[i]["received_ts"]) <= t:
            batch.append(sim.records[i])
            i += 1
        if batch:
            repo.load(batch, t, "sample")
        loop.tick(t)
        t += timedelta(seconds=step_s)


@pytest.fixture(scope="module")
def looped(sample_dir, replayed):
    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    s = Settings(judge_loop=True, default_run_id="sample", loop_baseline_wafers=4)  # 샘플은 설비당 25매뿐 — 조회 API와 같은 4매
    loop = JudgeLoop(FmcData(repo, s), "sample", live_state=lambda: A08)
    play(sim, repo, loop)
    return sim, repo, loop, replayed[2].alerts


def grp(r):
    return json.loads(r["message"])["group"]


def key(r):
    return (r["at_ts"], r["equipment_id"], r["hop_id"], r["from_state"], r["to_state"])


def test_경로_전이_알람은_적재Job과_같다(looped):
    _, repo, _, loader_alerts = looped
    path = [r for r in repo.alert_rows if r["hop_id"] != VALUE_HOP]
    assert [key(r) for r in path] == [key(r) for r in loader_alerts]
    assert len(path) == 11 and all(r["equipment_id"] and r["hop_id"] and r["from_state"] and r["to_state"] and r["at_ts"]
                                   for r in path)


def test_값이상은_상태전이로_7항목과_함께(looped):
    _, repo, _, _ = looped
    val = [r for r in repo.alert_rows if r["hop_id"] == VALUE_HOP]
    assert {r["equipment_id"] for r in val} == {"EQP-03", "EQP-07"}
    # 0.3.0: 계통마다 번갈아(중복 없음). 샘플은 EQP-03 rf(A05 Sliding)·oes(OES 창), EQP-07 gas(A08 MFC)·thermal(히터)
    assert {(r["equipment_id"], grp(r)) for r in val} == {("EQP-03", "rf"), ("EQP-03", "oes"), ("EQP-07", "gas"),
                                                         ("EQP-07", "thermal")}
    for eq, g in {(r["equipment_id"], grp(r)) for r in val}:
        states = [r["to_state"] for r in val if r["equipment_id"] == eq and grp(r) == g]
        assert states[0] == "anomaly" and all(a != b for a, b in zip(states, states[1:]))  # 번갈아(중복 없음)
    first07 = json.loads(next(r for r in val if r["equipment_id"] == "EQP-07")["message"])
    items = first07["items"]
    assert all(items.get(k) not in (None, "") for k in SEVEN)
    assert items["classification"]["code"] == "part_mfc" and items["sensor"] == "NH3_FLOW"
    assert items["rule"] in ("sigma5_single", "sigma4_double", "ewma") and items["auto_requalify"] is False
    assert items["group"] == "gas" and items["since"] and items["affected_wafers"] == [items["wafer_id"]]


def test_KPI는_주입정답으로_탐지율과_오경보율(looped):
    _, _, loop, _ = looped
    k = loop.kpi()
    # W1-P3-06 K: FMC_WAFER_SETTLE_S 기본 5 → 2초 — 샘플 끝 웨이퍼 1매가 더 '끝남'으로 판정돼 28 → 29(settle 5초면 그대로 28)
    # 2026-11-28: FMC_LOOP_BASELINE_FROM_START=1 — 첫 주기(start + 5초)보다 먼저 시작한 웨이퍼 1매가 기준선에서 빠져
    # 기준선이 1매 늦게 차고 판정 웨이퍼가 1매 줄었다(29 → 28). 알람·계통 전이는 그대로(위 시험).
    assert k["judged_wafers"] == 28 and k["source"] == "judge_loop"
    assert k["baseline"]["state"] == "ready" and k["baseline"]["note"] is None
    assert 0 < k["detection_rate"] <= 1 and k["fp_rate"] is not None and k["unknown_truth_wafers"] == 0


def test_재시작해도_같은_전이를_다시_쓰지_않는다(looped):
    sim, repo, _, _ = looped
    before = len(repo.alert_rows)
    again = JudgeLoop(FmcData(repo, Settings(judge_loop=True, loop_baseline_wafers=4)), "sample", live_state=lambda: None)
    rows = again.tick(sim.end)
    assert [r for r in rows if r["hop_id"] != VALUE_HOP] == []
    assert len(repo.alert_rows) == before + len(rows)
    val = [r for r in repo.alert_rows if r["hop_id"] == VALUE_HOP]
    for eq, g in {(r["equipment_id"], grp(r)) for r in val}:
        states = [r["to_state"] for r in val if r["equipment_id"] == eq and grp(r) == g]
        assert all(a != b for a, b in zip(states, states[1:]))


def test_루프가_켜지면_장비상태와_알람목록이_ops_alert를_따른다(looped):
    sim, repo, loop, _ = looped
    app = create_app(Settings(judge_loop=True), repo, FixedClock(sim.end))
    app.state.monitor.loop = loop
    c = TestClient(app)
    items = c.get("/api/fmc/equipment?run_id=sample").json()["items"]
    last = {(r["equipment_id"], grp(r)): r["to_state"] for r in repo.alert_rows if r["hop_id"] == VALUE_HOP}
    for i in items:
        on = sorted(g for (eq, g), st in last.items() if eq == i["equipment_id"] and st == "anomaly")
        assert i["value_alarm"] == bool(on) and sorted(b["group"] for b in i["value_anomalies"]) == on
    al = c.get("/api/fmc/alerts?run_id=sample&limit=1000").json()["items"]
    val = [a for a in al if a["kind"] == "value"]
    assert val and all(a["hop_id"] == "VALUE" and not a["message"].startswith("{") for a in val)
    an = [a for a in val if a["to_state"] == "anomaly"]
    assert an and all(all(k in a["value_anomaly"] for k in SEVEN) for a in an)
    assert all(a["kind"] == "path" for a in al if a["hop_id"] != "VALUE")
    assert c.get("/api/fmc/line/summary?run_id=sample").json()["kpi"]["source"] == "judge_loop"


def test_fmc_live_주소가_없으면_정답모름():
    loop = JudgeLoop(FmcData(FakeRepo(), Settings()), "live")
    assert loop._fetch_live_state() is None


def test_KPI_정답_규칙_A05는_첫_웨이퍼만_path는_값이상아님():
    from datetime import datetime, timezone

    from fmc_data.value_judge import Wafer

    loop = JudgeLoop(FmcData(FakeRepo(), Settings()), "live")
    t = datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)
    inj = [{"equipment_id": "EQP-01", "kind": "A05", "since": "2026-11-27T12:00:00.000Z"},
           {"equipment_id": "EQP-02", "kind": "path:LINK", "since": "2026-11-27T12:00:00.000Z"},
           {"equipment_id": "EQP-03", "kind": "chamber", "since": "2026-11-27T12:00:00.000Z"}]

    def w(sec):
        return Wafer("W", "CH-A", 1, t + timedelta(seconds=sec))

    assert loop._truth("EQP-01", w(-15), inj) is False  # 주입 전 웨이퍼
    assert [loop._truth("EQP-01", w(s), inj) for s in (5, 20, 35)] == [True, False, False]  # Sliding 첫 매만
    assert loop._truth("EQP-02", w(5), inj) is False  # 경로 장애는 값 정답 아님
    assert [loop._truth("EQP-03", w(s), inj) for s in (5, 20)] == [True, True]  # 드리프트는 계속


# ---------- 건 단위 탐지율·탐지 지연(W1-P3-06 R, 계약 0.3.0) ----------
E0 = datetime(2026, 11, 28, 0, 0, 0, tzinfo=timezone.utc)


def ev(eq: str, kind: str, sec: float = 0.0) -> dict:
    """주입 건 1건(fmc-live /demo/state injected 모양)."""
    return {"equipment_id": eq, "kind": kind,
            "since": (E0 + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S.000Z")}


def ev_loop(**kw) -> JudgeLoop:
    return JudgeLoop(FmcData(FakeRepo(), Settings(**kw)), "live", live_state=lambda: None)


def feed(loop: JudgeLoop, eq: str, secs, alarm_at=()) -> None:
    """판정 웨이퍼를 차례로 KPI에 넣는다(alarm_at에 든 번째 웨이퍼만 알람). 주입 이력은 시험이 _track으로 직접 만든다."""
    for n, sec in enumerate(secs, 1):
        w = Wafer(f"{eq}-W{n:02d}", "CH-A", n, E0 + timedelta(seconds=sec))
        alarms = {"gas": Alarm("즉시", [2001], "sigma5_single")} if n in alarm_at else {}
        loop._count(eq, w, make_result(w, {2001: 6.0}, alarms), [])


def test_KPI_건단위_늦게_잡아도_탐지_지연을_기록한다():
    """서서히 진행하는 건: 앞 3매는 못 잡고 4매째에 알람 → 건은 '탐지'(웨이퍼 단위면 탐지율 0.7로 보였다)."""
    loop = ev_loop()
    loop._track([ev("EQP-01", "A08")], E0)
    feed(loop, "EQP-01", [15 * i for i in range(10)], alarm_at=(4,))
    k = loop.kpi()
    assert (k["injected_events"], k["detected_events"], k["detection_rate"]) == (1, 1, 1.0)
    assert k["detect_delay_wafers_p50"] == 4
    # 주입 중 웨이퍼는 램프 구간이라도 정답 '정상'이 아니다 → FP를 부풀리지 않는다
    assert loop.k.normal == 0 and loop.k.abnormal == 10 and k["fp_rate"] == 0.0


def test_KPI_방금_주입된_건은_아직_세지_않는다():
    """탐지 기한(FMC_KPI_EVENT_WAFERS, 기본 10매) 전이면 미탐지가 아니다 → 분모에 넣지 않는다."""
    loop = ev_loop()
    loop._track([ev("EQP-02", "A06")], E0)
    feed(loop, "EQP-02", [15 * i for i in range(3)])
    k = loop.kpi()
    assert (k["injected_events"], k["detected_events"], k["detection_rate"]) == (0, 0, None)
    feed(loop, "EQP-02", [15 * i for i in range(3, 10)])  # 기한(10매)이 지났는데도 못 잡음 → 미탐지
    k = loop.kpi()
    assert (k["injected_events"], k["detected_events"], k["detection_rate"]) == (1, 0, 0.0)
    assert k["detect_delay_wafers_p50"] is None


def test_KPI_해제된_건은_못_잡았으면_미탐지로_센다():
    loop = ev_loop()
    loop._track([ev("EQP-03", "A07")], E0)
    feed(loop, "EQP-03", [15, 30])  # 기한 전이지만
    loop._track([], E0 + timedelta(seconds=40))  # 해제를 봤다 → 건이 끝났으니 센다
    k = loop.kpi()
    assert (k["injected_events"], k["detected_events"], k["detection_rate"]) == (1, 0, 0.0)


def test_KPI_A05는_단발이라_첫_1매로_센다():
    """A05(Sliding)는 주입 뒤 첫 웨이퍼 1매만 이상 → 기한 10매를 기다리지 않고 1매로 판정한다."""
    hit = ev_loop()
    hit._track([ev("EQP-04", "A05")], E0)
    feed(hit, "EQP-04", [15, 30, 45], alarm_at=(1,))
    k = hit.kpi()
    assert (k["injected_events"], k["detected_events"], k["detect_delay_wafers_p50"]) == (1, 1, 1)
    assert hit.k.abnormal == 1 and hit.k.normal == 2  # 2·3매째는 정답 '정상'
    miss = ev_loop()
    miss._track([ev("EQP-04", "A05")], E0)
    feed(miss, "EQP-04", [15, 30, 45])
    assert miss.kpi()["detection_rate"] == 0.0


def test_KPI_한_장비에_건_둘이면_둘_다_센다():
    """건마다 '그 건의 몇 번째 판정 웨이퍼'를 따로 센다. 어느 건이 낸 알람인지는 계약만으로 못 가리므로 둘 다 탐지로 센다."""
    loop = ev_loop()
    loop._track([ev("EQP-05", "A07"), ev("EQP-05", "A08", 30)], E0)
    feed(loop, "EQP-05", [15 * i for i in range(10)], alarm_at=(4,))  # 4매째(45초) = A07 4매째·A08 2매째
    k = loop.kpi()
    assert (k["injected_events"], k["detected_events"], k["detection_rate"]) == (2, 2, 1.0)
    assert k["detect_delay_wafers_p50"] == 3.0  # (2 + 4) / 2 — 짝수면 가운데 둘의 평균
    assert loop.k.judged == 10 and loop.k.abnormal == 10  # 웨이퍼 단위 카운터는 그대로 1매 = 1건


def test_KPI_탐지지연은_건들의_중앙값():
    loop = ev_loop()
    loop._track([ev(f"EQP-0{i}", "A08") for i in (1, 2, 3)], E0)
    for eq, at in (("EQP-01", 1), ("EQP-02", 4), ("EQP-03", 2)):
        feed(loop, eq, [15 * i for i in range(10)], alarm_at=(at,))
    k = loop.kpi()
    assert (k["injected_events"], k["detected_events"]) == (3, 3)
    assert k["detect_delay_wafers_p50"] == 2  # 1 · 2 · 4


# ---------- 재시작 회귀(2026-11-28 실측: 정상 장비 2대가 영구 알람, fp_rate 0.259) ----------
R0 = datetime(2026, 11, 28, 4, 0, 0, tzinfo=timezone.utc)


def dep_wafers(repo: FakeRepo, eq: str, n: int, t0: datetime, drift_sd: float = 0.0, first: int = 1,
               run_id: str = "live") -> datetime:
    """DEP 단계 표본으로 웨이퍼 n매를 적재한다(센서마다 8점, 웨이퍼 15초 간격). drift_sd = 모든 센서를 공칭 σ의 몇 배만큼
    같은 쪽으로 민 값(주입 중 웨이퍼 흉내 — 후보 전체가 쏠려 screen_wafers로는 못 걸러낸다). 마지막 표본 시각을 돌려준다."""
    from fmc_data.value_model import SENSORS

    def iso(t):
        return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    last = t0
    for i in range(n):
        wid, since = f"{eq}-W{first + i:03d}", (first + i) % 25
        start = t0 + timedelta(seconds=15 * i)
        recs = []
        for s in SENSORS:
            for j in range(8):
                ts = start + timedelta(seconds=0.5 * j)
                last = max(last, ts)
                recs.append({"record_type": "trace", "collect_id": f"{wid}-{s.svid}-{j}", "equipment_id": eq,
                             "svid": s.svid, "value": s.mean + s.slope * since + drift_sd * s.sd, "step_id": "DEP",
                             "wafer_id": wid, "chamber_id": "CH-A", "wafers_since_clean": since,
                             "received_ts": iso(ts), "event_ts": iso(ts)})
        repo.load(recs, start + timedelta(seconds=5), run_id)
    return last


def restart_loop(repo: FakeRepo, started_at: datetime, **kw) -> JudgeLoop:
    """재시작한 루프(ops.alert에서 상태를 되살리고 started_at에 떴다)."""
    s = Settings(judge_loop=True, **kw)
    loop = JudgeLoop(FmcData(repo, s), "live", live_state=lambda: [])
    loop.started_at = started_at
    loop.seed()
    return loop


def test_되살린_이상_상태도_정상_웨이퍼_K매면_복귀한다():
    """① 재시작 때 ops.alert에서 되살린 anomaly는 기준선을 배우는 동안에도 복귀해야 한다.
    실측: EQP-03이 2시간 전 주입으로 anomaly가 된 뒤 정상 웨이퍼가 계속 들어와도 복귀 행이 없었다."""
    from fmc_data.alerts import value_alert_row

    repo = FakeRepo()
    items = {"equipment_id": "EQP-03", "group": "gas", "svid": 2001, "sensor": "NH3_FLOW", "value": 95.0,
             "expected": 80.0, "rule": "sigma5_single", "recommended_action": "확인",
             "classification": {"label": "MFC", "code": "part_mfc", "similarity": 0.9}}
    repo.insert_alerts("live", [value_alert_row(R0, "EQP-03", "anomaly", items, "gas")])
    last = dep_wafers(repo, "EQP-03", 3, R0 + timedelta(seconds=10))
    loop = restart_loop(repo, R0 + timedelta(seconds=5), recover_k=2, loop_baseline_wafers=25)
    assert loop.values["EQP-03"].groups["gas"].state == "anomaly"  # 되살렸다

    now = last + timedelta(seconds=5)
    rows = loop._value("EQP-03", now, [])
    assert loop.values["EQP-03"].groups["gas"].state == "ok"  # 기준선은 아직(3/25매)인데도 복귀했다
    assert loop.values["EQP-03"].base is None
    assert [(r["equipment_id"], r["hop_id"], r["from_state"], r["to_state"], grp(r)) for r in rows] == \
           [("EQP-03", VALUE_HOP, "anomaly", "ok", "gas")]
    assert loop.baseline_status("EQP-03") == {"state": "learning", "wafers": 3, "need": 25,
                                              "note": "기준선 학습 중 (3/25매)"}


def test_기동_전_웨이퍼는_기준선에_쓰지_않는다():
    """② 재시작 전(지난 프로세스 수명)에 주입 중이던 웨이퍼가 DB에 남아 있어도 기준선에 넣지 않는다.
    실측: fmc-live가 주입 이력 없이 다시 떠 그 웨이퍼의 정답이 '정상'으로 보였고(screen_wafers도 쏠린 드리프트는
    못 거른다) 기준선이 끌려가 정상 데이터가 EQP-06 +42.8σ로 읽혔다."""
    repo = FakeRepo()
    # 기동 전: 10σ 쏠린 웨이퍼 6매 → 기동 → 정상 웨이퍼 6매
    pre_end = dep_wafers(repo, "EQP-06", 6, R0, drift_sd=10.0, first=1)
    started = pre_end + timedelta(seconds=5)
    last = dep_wafers(repo, "EQP-06", 6, started + timedelta(seconds=5), drift_sd=0.0, first=7)
    now = last + timedelta(seconds=5)

    loop = restart_loop(repo, started, loop_baseline_wafers=4, judge_lookback_s=600.0)
    loop._value("EQP-06", now, [])
    st = loop.values["EQP-06"]
    assert st.base is not None  # 기동 뒤 4매로 배웠다
    assert all(abs(st.base[s.svid] - s.mean) < 1e-9 for s in SENSORS)  # 10σ 쏠린 기동 전 웨이퍼가 섞이지 않았다
    assert loop.k.false_alarms == 0 and loop.k.alarms == 0  # 판정한 정상 웨이퍼가 알람을 내지 않았다
    assert loop.kpi()["fp_rate"] == 0.0 and loop.baseline_status("EQP-06")["state"] == "ready"

    # 끄면(FMC_LOOP_BASELINE_FROM_START=0) 예전 동작 — 기동 전 웨이퍼로 기준선을 배워 정상 데이터가 알람이 된다
    old = restart_loop(repo, started, loop_baseline_wafers=4, judge_lookback_s=600.0,
                       loop_baseline_from_start=False)
    old._value("EQP-06", now, [])
    assert old.k.false_alarms > 0


def test_기준선_학습_상태는_계약_BaselineProgress와_같다(looped):
    """계약 0.3.0 추가 — kpi.baseline(라인 전체)·judgement.baseline(설비 1대)이 같은 스키마를 따른다."""
    import yaml

    from tests.conftest import CONTRACT
    from tests.openapi_check import validate

    if not CONTRACT.exists():
        pytest.skip(f"계약 없음: {CONTRACT}")
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    bp = spec["components"]["schemas"]["BaselineProgress"]
    _, _, loop, _ = looped
    fresh = JudgeLoop(FmcData(FakeRepo(), Settings(judge_loop=True)), "live", live_state=lambda: None)
    assert validate(loop.kpi(), spec["components"]["schemas"]["Kpi"], spec) == []
    for inst in (loop.kpi()["baseline"], loop.baseline_status("EQP-03"), fresh.baseline_status(),
                 fresh.baseline_status("EQP-01")):
        assert validate(inst, bp, spec) == []
    assert fresh.baseline_status("EQP-01") == {"state": "learning", "wafers": 0, "need": 25,
                                               "note": "기준선 학습 중 (0/25매)"}


def test_센서마다_샘플링이_달라도_웨이퍼를_판정한다_fmc_live():
    """히터 0.2 Hz(DEP 8초에 1~2점)·가스 0.5 Hz(4점)·RF 1 Hz(8점). 고정 6점 기준이면 0매 — 센서별 기준이면 끊김 웨이퍼만 뺀다."""
    from datetime import datetime, timezone

    from fmc_data.value_judge import summarize
    from fmc_data.value_model import SENSORS

    hz = {1004: 0.2, 1010: 0.2, 1011: 0.5, 9701: 0.5, 2001: 0.5, 2002: 0.5}
    t = datetime(2026, 11, 27, tzinfo=timezone.utc)
    rows = []
    for k, wid in enumerate(["W1", "W2", "W3"]):
        for s in SENSORS:
            n = {0.2: 2 - (k == 1), 0.5: 4}.get(hz.get(s.svid), 8)  # W2는 히터 1점
            if wid == "W3" and s.svid == 1001:
                n = 3  # W3: RF 표본이 끊김으로 3점만
            rows += [(wid, "CH-A", 1, s.svid, s.mean, t + timedelta(seconds=15 * k + i)) for i in range(n)]
    assert [w.wafer_id for w in summarize(rows, 6)] == ["W1", "W2"]
