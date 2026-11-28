"""PostgreSQL 통합 — 적재 멱등과 주입 이상 진단을 끝까지 돌린다. FMC_PG_DSN에 접속 못 하면 건너뛴다.

시나리오 변형(scenarios/*.yaml)은 시뮬레이터(../fmc-simulator)로 그 자리에서 만들어 돌린다
— 같은 샘플에 맞춘 규칙이 이상 시각·구간·주기를 바꿔도 맞는지(과적합 확인).
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from fmc_tracer import db
from fmc_tracer.evaluate import evaluate
from fmc_tracer.replay import SimRun, run

HERE = Path(__file__).resolve().parent.parent
SIM_PKG = HERE.parent / "fmc-simulator"
pytestmark = pytest.mark.pg


@pytest.fixture(scope="module")
def conn():
    try:
        c = db.connect()
    except Exception as e:  # 접속 실패 = 환경 없음
        pytest.skip(f"PostgreSQL 없음: {type(e).__name__}")
    yield c
    c.close()


def _run(conn, out_dir, run_id, **kw):
    sim = SimRun.read(out_dir)
    res = run(sim, conn, run_id, echo=lambda *_: None, **kw)
    return sim, res, evaluate(sim, res)


def test_샘플_두번_적재해도_중복은_무시되고_진단은_모두_맞다(conn):
    sim, res, ev = _run(conn, SIM_PKG / "sample", "pytest-sample", reload_twice=True)
    assert res.loaded == len(sim.records)
    assert res.duplicates == len(sim.records)
    assert (ev["correct"], ev["scored"], ev["false_alarm_steps"]) == (4, 4, 0)


def _simulate(cfg: Path, out: Path, *extra: str) -> Path:
    if shutil.which("uv") is None:
        pytest.skip("uv 없음")
    subprocess.run(["uv", "run", "--project", str(SIM_PKG), "fmc-sim", "--config", str(cfg), "--out", str(out), *extra],
                   check=True, capture_output=True)
    return out


@pytest.mark.parametrize("name", ["v1_shift", "v2_swap", "v3_link30"])
def test_변형_시나리오도_모두_맞고_오탐이_없다(conn, tmp_path, name):
    out = _simulate(HERE / "scenarios" / f"{name}.yaml", tmp_path / name)
    _, _, ev = _run(conn, out, f"pytest-{name}")
    assert ev["correct"] == ev["scored"] > 0, ev["cases"]
    assert ev["false_alarm_steps"] == 0, ev["false_alarm_examples"]


def test_이상_없는_실행은_알림_0건(conn, tmp_path):
    out = _simulate(SIM_PKG / "config" / "sample.yaml", tmp_path / "clean", "--no-anomalies")
    _, res, ev = _run(conn, out, "pytest-clean")
    assert res.alerts == [] and ev["false_alarm_steps"] == 0
