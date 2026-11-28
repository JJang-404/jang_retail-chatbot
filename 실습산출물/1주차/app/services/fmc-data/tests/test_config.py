"""환경 변수 설정 — 기본값·형 변환·비밀 값 가리기(R-3)."""

import pytest

from fmc_data.config import load_settings


def test_기본값():
    s = load_settings({})
    assert (s.port, s.clock, s.step_s, s.delayed_x, s.down_x, s.recover_k) == (8082, "wall", 5.0, 2.0, 5.0, 2)
    assert s.pg_dsn == "postgresql://fmc@127.0.0.1:55432/fmc" and s.run_rule_n == 0


def test_환경변수로_바꾼다():
    s = load_settings({"FMC_PG_DSN": "postgresql://ro:pw@db:5432/fmc", "FMC_DATA_PORT": "9000", "FMC_CLOCK": "data",
                       "FMC_STEP_S": "10", "FMC_STAGE_HOP": ""})
    assert (s.port, s.clock, s.step_s, s.stage_hop) == (9000, "data", 10.0, "")


def test_로그용_설정에는_비밀번호가_가려진다():
    d = load_settings({"FMC_PG_DSN": "postgresql://ro:pw-secret@db:5432/fmc"}).public_dict()
    assert d["pg_dsn"] == "postgresql://ro:***@db:5432/fmc" and "pw-secret" not in str(d)


def test_잘못된_시계는_거부():
    with pytest.raises(ValueError):
        load_settings({"FMC_CLOCK": "moon"})
