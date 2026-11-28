"""시뮬레이터 샘플(경로 장애 4종 + 값 이상 4종)을 가짜 저장소로 재생 — 적재 → 판정 → 알람까지 결정적으로 돈다.

샘플 경로 장애 = 시제품 E PATH_FAULTS 4종과 같은 종류: A01 수집기 끊김 · A02 통신(LINK) 끊김 · A03 장비 PC 끊김 · A04 통신 지연.
"""

from fmc_data.config import Settings
from fmc_data.evaluate import evaluate, evaluate_alerts
from fmc_data.loader import SimRun, run
from fmc_data.service import FmcData
from fmc_data.value_judge import judge_wafers, summarize
from fmc_data.value_model import classify
from tests.fakes import FakeRepo


def test_경로장애_4종_원인구간_모두_일치_오탐_0(replayed):
    sim, _, res = replayed
    ev = evaluate(sim.manifest, res.timeline)
    assert (ev["correct"], ev["scored"], ev["false_alarm_steps"]) == (4, 4, 0), ev["cases"]
    lat = sorted(c["detect_latency_s"] for c in ev["cases"] if c.get("detect_latency_s") is not None)
    assert lat == [10.0, 25.0, 25.0, 45.0]  # 트레이서 README 2026-11-23 결과와 같은 감지 지연


def test_알람_테이블에_맞는_구간_상태로_남고_오탐_0(replayed):
    sim, repo, res = replayed
    ea = evaluate_alerts(sim.manifest, repo.alert_rows)
    assert (ea["hit"], ea["scored"], ea["false_positive_alerts"]) == (4, 4, 0), ea
    assert ea["five_items_filled"] and ea["alerts"] == len(res.alerts) == 11


def test_두번_적재해도_중복은_무시된다(sample_dir):
    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    res = run(sim, repo, FmcData(repo, Settings()), "twice", reload_twice=True, echo=lambda *_: None)
    assert res.loaded == len(sim.records) and res.duplicates == len(sim.records)


def test_값_이상_4종이_웨이퍼_판정으로_잡히고_분류된다(replayed):
    sim, repo, _ = replayed
    t = repo.max_ingested("sample")
    s = Settings()
    found = {}
    for eq in sim.equipment:
        ws = summarize(repo.value_rows("sample", eq, "DEP", t), s.value_min_samples)
        _, results = judge_wafers(ws, s.baseline_wafers, None)
        for r in results:
            if r.alarm:
                found.setdefault((eq, classify(r.alarm)), r.wafer.wafer_id)
    assert found[("EQP-03", "event_wafer")] == "LOT-03-0001-W09"  # A06 Sliding(한 장)
    assert ("EQP-03", "sensor_oes") in found  # A07 OES 이득 감소
    assert ("EQP-07", "part_mfc") in found  # A08 NH3 MFC drift
    assert ("EQP-07", "temp_ctrl") in found  # A05 HTR_PV drift — 온도 값만 벗어남


def test_이상_없는_웨이퍼는_값_알람이_없다(sample_dir, tmp_path):
    """샘플의 값 이상이 없는 앞쪽(EQP-07 W11까지)에서는 알람 0 — 오경보 확인."""
    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    run(sim, repo, FmcData(repo, Settings()), "s", echo=lambda *_: None)
    t = repo.max_ingested("s")
    ws = summarize(repo.value_rows("s", "EQP-07", "DEP", t), 6)
    _, results = judge_wafers(ws, 4, None)
    early = [r for r in results if r.wafer.wafer_id <= "LOT-07-0001-W11"]
    assert early and not any(r.alarm for r in early)
