"""장애 주입 적중(실제 PostgreSQL) — 시나리오 3종(트레이서 scenarios) + 경로 장애 4종(시뮬레이터 샘플)을 재생해
API 판정의 원인 구간 일치율 100%(FMC-NFR-03)·오탐 0·적재 Job 판정 = API 판정을 확인한다.

FMC_DATA_TEST_DSN(시험 전용 DB — 예: postgresql://fmc@127.0.0.1:55432/fmc_data_w1p402, V1__init.sql 적용)이 없으면 건너뛴다.
시나리오 출력은 시뮬레이터 정본 코드(산출물/services/fmc-simulator/src)를 읽기만 해서 tmp 폴더에 만든다(정본 폴더에 쓰지 않음).
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import SIM_PKG, TRACER_SCENARIOS

pytestmark = pytest.mark.pg
DSN = os.environ.get("FMC_DATA_TEST_DSN")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


@pytest.fixture(scope="module")
def hit():
    if not DSN:
        pytest.skip("FMC_DATA_TEST_DSN 없음")
    import hit_test

    return hit_test


def _simulate(cfg: Path, out: Path, *extra: str) -> Path:
    if shutil.which("uv") is None or not cfg.exists():
        pytest.skip("uv 또는 시나리오 설정 없음")
    env = {**os.environ, "PYTHONPATH": str(SIM_PKG / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(["uv", "run", "--no-project", "--python", "3.12", "--with", "pyyaml==6.0.4", "--with",
                    "jsonschema==4.26.0", "--with", "rfc3339-validator==0.1.4", "python", "-m", "fmc_simulator.cli",
                    "--config", str(cfg), "--out", str(out), *extra], check=True, capture_output=True, env=env, cwd=out.parent)
    return out


def _check(r):
    assert r["eval"]["correct"] == r["eval"]["scored"], r["eval"]["cases"]
    assert r["alerts_eval"]["hit"] == r["alerts_eval"]["scored"], r["alerts_eval"]["cases"]
    assert r["eval"]["false_alarm_steps"] == 0, r["eval"]["false_alarm_examples"]
    assert r["alerts_eval"]["false_positive_alerts"] == 0, r["alerts_eval"]["false_positive_examples"]
    assert r["api_mismatch"] == [] and r["alerts_eval"]["five_items_filled"]


def test_경로장애_4종_샘플(hit, sample_dir):
    r = hit.replay(sample_dir, DSN)
    _check(r)
    assert r["eval"]["scored"] == 4


@pytest.mark.parametrize("name", ["v1_shift", "v2_swap", "v3_link30"])
def test_시나리오_3종(hit, tmp_path, name):
    r = hit.replay(_simulate(TRACER_SCENARIOS / f"{name}.yaml", tmp_path / name), DSN)
    _check(r)
    assert r["eval"]["scored"] > 0


def test_이상_없는_실행은_알람_0(hit, tmp_path):
    r = hit.replay(_simulate(SIM_PKG / "config" / "sample.yaml", tmp_path / "clean", "--no-anomalies"), DSN)
    _check(r)
    assert r["alerts"] == 0
