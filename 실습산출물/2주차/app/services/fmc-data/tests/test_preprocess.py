"""전처리 엔진(W1-P3-06 §6, FMC-F010-AC3·AC4) — 손으로 계산한 기대값과 정확히 같은지 본다. DB 없음."""

from datetime import datetime, timedelta, timezone

import pytest

from fmc_data.preprocess import (
    ConfigError, PreprocessConfig, RawPoint, mark, process, raw_summary, series, summarize,
)

T0 = datetime(2026, 11, 27, 0, 0, 0, tzinfo=timezone.utc)


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


def cfg(**kw) -> PreprocessConfig:
    return PreprocessConfig.from_dict(kw)


def wafer() -> tuple[list[RawPoint], dict]:
    """STABILIZE 0~1초(10·11), DEP 2~9초(100~107), PURGE 10초(50). 1 Hz."""
    pts = [RawPoint(at(0), 10.0, "STABILIZE"), RawPoint(at(1), 11.0, "STABILIZE")]
    pts += [RawPoint(at(2 + i), 100.0 + i, "DEP") for i in range(8)]
    pts += [RawPoint(at(10), 50.0, "PURGE")]
    return pts, {"STABILIZE": at(0), "DEP": at(2), "PURGE": at(10)}


def test_기본값은_설계서_6절_표와_같다():
    d = PreprocessConfig().to_dict()
    assert d == {"steps": ["STABILIZE", "DEP", "PURGE", "PUMP"], "settle_s": 3.0, "outlier": {"method": "sigma", "k": 4.0},
                 "missing": "interpolate", "resample_hz": 1.0, "summary": ["mean"]}


def test_안정화_구간_3초는_Step마다_시작부터_뺀다():
    pts, starts = wafer()
    r = process(pts, PreprocessConfig(), starts, ("mean", "max", "min", "slope"))
    st = {(p.ts, p.status) for p in r.marked}
    # STABILIZE 2점·DEP 앞 3점(2·3·4초)·PURGE 1점(시작 0초) 제외 → DEP 5~9초(103~107)만 남음
    assert [p.value for p in r.marked if p.status == "kept"] == [103.0, 104.0, 105.0, 106.0, 107.0]
    assert sum(1 for _, s in st if s == "excluded") == 6
    assert all(p.reason == "안정화 구간(Step 시작 후 3초 안)" for p in r.marked if p.status == "excluded")
    assert r.summary == {"mean": 105.0, "max": 107.0, "min": 103.0, "slope": 1.0}


def test_Step_선택_밖은_사유와_함께_제외():
    pts, starts = wafer()
    m = mark(pts, cfg(steps=["DEP"], settle_s=0), starts)
    assert [p.reason for p in m if p.step_id != "DEP"] == ["Step 제외(STABILIZE)"] * 2 + ["Step 제외(PURGE)"]
    assert summarize(series(m, cfg(steps=["DEP"], settle_s=0), starts))["mean"] == 103.5


def test_시그마_이상치_k2_는_한_점만_뺀다():
    # 10·10·…·10·50 (10점): 평균 14, 표본 σ = √160 = 12.649… → ±2σ = 25.30 → 50(편차 36)만 밖
    pts = [RawPoint(at(i), 10.0, "DEP") for i in range(9)] + [RawPoint(at(9), 50.0, "DEP")]
    c = cfg(steps=["DEP"], settle_s=0, outlier={"method": "sigma", "k": 2})
    r = process(pts, c, {"DEP": at(0)})
    ex = [p for p in r.marked if p.status == "excluded"]
    assert [p.value for p in ex] == [50.0]
    assert ex[0].reason.startswith("이상치(±2σ 밖 — 평균 14, σ 12.6491")
    assert r.summary["mean"] == 10.0
    # 기본 k=4면 같은 점이 남는다(10점에서 한 점의 최대 z = 9/√10 = 2.85)
    assert process(pts, cfg(steps=["DEP"], settle_s=0), {"DEP": at(0)}).summary["mean"] == 14.0


def test_IQR_이상치():
    # [1,2,3,4,100]: Q1 = 2, Q3 = 4(선형 보간), IQR 2 → k=1.5 범위 -1~7 → 100 제외
    pts = [RawPoint(at(i), v, "DEP") for i, v in enumerate([1.0, 2.0, 3.0, 4.0, 100.0])]
    r = process(pts, cfg(steps=["DEP"], settle_s=0, outlier={"method": "iqr", "k": 1.5}, resample_hz=None),
                {"DEP": at(0)})
    assert [p.value for p in r.marked if p.status == "excluded"] == [100.0]
    assert "범위 -1~7" in next(p.reason for p in r.marked if p.status == "excluded")
    assert r.summary["mean"] == 2.5


def test_결측_보간과_제외():
    vals = [10.0, None, 14.0, None, None, 20.0]
    pts = [RawPoint(at(i), v, "DEP") for i, v in enumerate(vals)]
    base = dict(steps=["DEP"], settle_s=0, resample_hz=None)
    r = process(pts, cfg(**base), {"DEP": at(0)})
    assert [(p.value, p.status) for p in r.marked] == [
        (10.0, "kept"), (12.0, "filled"), (14.0, "kept"), (16.0, "filled"), (18.0, "filled"), (20.0, "kept")]
    assert r.marked[1].reason == "결측 보간(앞뒤 값 선형)"
    assert r.summary["mean"] == 15.0
    d = process(pts, cfg(**base, missing="drop"), {"DEP": at(0)})
    assert [p.reason for p in d.marked if p.status == "excluded"] == ["결측 제외"] * 3
    assert d.summary["mean"] == pytest.approx(44 / 3, abs=1e-12)


def test_앞이나_뒤_값이_없는_결측은_보간하지_않는다():
    pts = [RawPoint(at(0), None, "DEP"), RawPoint(at(1), 5.0, "DEP"), RawPoint(at(2), 7.0, "DEP")]
    m = mark(pts, cfg(steps=["DEP"], settle_s=0), {"DEP": at(0)})
    assert (m[0].status, m[0].reason) == ("excluded", "결측(보간할 앞뒤 값 없음)")


def test_리샘플_2Hz는_사이를_선형_보간():
    pts = [RawPoint(at(i), 10.0 * i, "DEP") for i in range(3)]  # 0·10·20 (1 Hz)
    s = series(mark(pts, cfg(steps=["DEP"], settle_s=0, resample_hz=2), {"DEP": at(0)}),
               cfg(steps=["DEP"], settle_s=0, resample_hz=2), {"DEP": at(0)})
    assert [(p.ts, p.value, p.status) for p in s] == [
        (at(0), 0.0, "kept"), (at(0.5), 5.0, "filled"), (at(1), 10.0, "kept"), (at(1.5), 15.0, "filled"),
        (at(2), 20.0, "kept")]
    assert s[1].reason == "리샘플 보간(2 Hz)"
    assert summarize(s)["mean"] == 10.0


def test_리샘플은_Step_시작_격자로_센서_시각을_맞춘다():
    # 센서 시각이 0.3초 어긋남(0.3·1.3·2.3초, 값 3·13·23). Step 시작 0초 → 1 Hz 격자 1·2초(0초는 첫 점 앞이라 안 만듦)
    pts = [RawPoint(at(i + 0.3), 10.0 * i + 3, "DEP") for i in range(3)]
    c = cfg(steps=["DEP"], settle_s=0)
    s = series(mark(pts, c, {"DEP": at(0)}), c, {"DEP": at(0)})
    assert [(p.ts, round(p.value, 9), p.status) for p in s] == [(at(1), 10.0, "filled"), (at(2), 20.0, "filled")]


def test_요약값_기울기와_원본요약():
    pts, starts = wafer()
    raw = raw_summary(pts, ("mean", "min", "max"))
    assert raw == {"mean": (10 + 11 + sum(range(100, 108)) + 50) / 11, "min": 10.0, "max": 107.0}
    assert summarize([], ("mean", "slope")) == {"mean": None, "slope": None}


@pytest.mark.parametrize("body", [
    {"steps": []}, {"settle_s": -1}, {"outlier": {"method": "mad", "k": 3}}, {"outlier": {"method": "sigma", "k": 0}},
    {"missing": "zero"}, {"resample_hz": 0}, {"summary": ["median"]}, {"summary": []}, {"settle_s": True},
])
def test_잘못된_설정은_거부(body):
    with pytest.raises(ConfigError):
        PreprocessConfig.from_dict(body)


def test_빠진_항목은_기본값_리샘플은_null로_끈다():
    c = PreprocessConfig.from_dict({"settle_s": 1, "resample_hz": None, "summary": ["max", "slope"]})
    assert (c.steps, c.settle_s, c.resample_hz, c.summary, c.outlier_k) == (
        ("STABILIZE", "DEP", "PURGE", "PUMP"), 1.0, None, ("max", "slope"), 4.0)
