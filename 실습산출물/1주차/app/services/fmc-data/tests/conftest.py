"""공용 픽스처. 입력 데이터는 시뮬레이터 정본 샘플(산출물/services/fmc-simulator/sample, 계약 v0.2, seed 42 — 읽기만)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fmc_data.config import Settings
from fmc_data.loader import SimRun, run
from fmc_data.service import FmcData
from tests.fakes import FakeRepo

REPO_ROOT = Path(__file__).resolve().parents[7]
SIM_PKG = Path(os.environ.get("FMC_SIM_PKG", REPO_ROOT / "산출물" / "services" / "fmc-simulator"))
TRACER_SCENARIOS = REPO_ROOT / "산출물" / "services" / "fmc-tracer" / "scenarios"
CONTRACT = Path(__file__).resolve().parents[4] / "P3_설계" / "api" / "fmc-data.yaml"


@pytest.fixture(scope="session")
def sample_dir() -> Path:
    d = SIM_PKG / "sample"
    if not (d / "manifest.json").exists():
        pytest.skip(f"시뮬레이터 샘플 없음: {d}")
    return d


@pytest.fixture(scope="session")
def replayed(sample_dir):
    """샘플을 가짜 저장소에 적재·판정까지 재생한 결과 (sim, repo, result). 결정적(같은 입력 → 같은 결과)."""
    sim = SimRun.read(sample_dir)
    repo = FakeRepo()
    res = run(sim, repo, FmcData(repo, Settings()), "sample", echo=lambda *_: None)
    return sim, repo, res
