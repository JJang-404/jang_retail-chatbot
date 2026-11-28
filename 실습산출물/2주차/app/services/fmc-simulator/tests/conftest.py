from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from fmc_simulator.generate import simulate

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CONFIG = ROOT / "config" / "sample.yaml"


def load_sample_config() -> dict:
    with open(SAMPLE_CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="session")
def config() -> dict:
    return load_sample_config()


@pytest.fixture(scope="session")
def result(config):
    """샘플 설정(이상 8건) 실행 결과."""
    return simulate(config)


@pytest.fixture(scope="session")
def baseline(config):
    """같은 시드, 이상만 뺀 기준 실행."""
    cfg = copy.deepcopy(config)
    cfg["anomalies"] = []
    return simulate(cfg)


def natural_key(r: dict) -> tuple:
    """이상 적용 전후에 같은 레코드를 짝짓는 키(수집 건 ID는 수신 순서로 매겨져 바뀔 수 있다)."""
    if r["record_type"] == "trace":
        return (r["equipment_id"], "trace", r["svid"], r["event_ts"])
    if r["record_type"] == "event":
        return (r["equipment_id"], "event", r["event_kind"], r["event_ts"])
    return (r["equipment_id"], r["hb_kind"], 0, r["event_ts"])


def all_rows(res) -> list[dict]:
    return res.trace + res.heartbeat + res.event


def quiet_config(config: dict) -> dict:
    """잡음 0·이상 없음 — 설정값이 그대로 나오므로 모델(드리프트·세정·종말점)을 정확히 검사할 수 있다."""
    cfg = copy.deepcopy(config)
    cfg["anomalies"] = []
    for s in cfg["sensors"]:
        s["noise_sd"] = 0.0
    return cfg
