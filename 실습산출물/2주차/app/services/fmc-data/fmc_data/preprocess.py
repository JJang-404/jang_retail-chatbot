"""전처리 엔진 — 웨이퍼 한 장·센서 하나의 trace를 정리해 요약값을 낸다(W1-P3-06 §6, FMC-F010-AC3·AC4). 순수 함수, DB 없음.

순서(점마다 상태 kept·excluded·filled와 사유를 남긴다 — '원본' 보기에서 그대로 그린다):
  1. Step 선택   : 설정 ``steps``에 없는 Step의 점 → excluded "Step 제외(…)"
  2. 안정화 구간 : Step 시작 시각(그 웨이퍼 모든 센서의 그 Step 첫 시각)부터 ``settle_s``초 안 → excluded "안정화 구간(…)"
  3. 이상치      : 남은 점을 Step별로 모아 한 번만 계산(n ≥ 3, 반복 제거 없음)
                   sigma = 표본 평균 ± k·표본표준편차(n−1) 밖, iqr = [Q1 − k·IQR, Q3 + k·IQR] 밖 → excluded "이상치(…)"
                   사분위수는 선형 보간(statistics.quantiles method='inclusive' = NumPy 기본 'linear'와 같음)
  4. 결측        : 값이 없는 점. interpolate = 같은 Step 안 앞뒤 남은 점으로 선형 보간 → filled "결측 보간"
                   (앞이나 뒤가 없으면 excluded "결측(보간할 앞뒤 값 없음)"), drop → excluded "결측 제외"
  5. 리샘플      : Step마다 격자 ``Step 시작 + settle_s + k/resample_hz``(모든 센서가 같은 격자 → 시각 정렬).
                   격자 위 점이 있으면(허용 오차 1 ms + 주기의 1%) 그 점 그대로, 없으면 앞뒤 선형 보간 → filled "리샘플 보간".
                   남은 점의 처음~끝 사이만 만든다(밖으로 늘리지 않음). resample_hz = None이면 하지 않는다.
  6. 요약값      : 전처리 결과 점 전체(선택 Step 합침)의 mean·max·min·slope(시간[초]에 대한 최소제곱 기울기, 단위/초)

기본값(§6 표): 전체 Step(레시피 RCP-SIN-A 4개), 3초, ±4σ, 보간, 1 Hz, 평균.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

DEFAULT_STEPS = ("STABILIZE", "DEP", "PURGE", "PUMP")  # 시뮬레이터 config/sample.yaml RCP-SIN-A 단계
OUTLIER_METHODS = ("sigma", "iqr", "none")
MISSING_METHODS = ("interpolate", "drop")
SUMMARY_STATS = ("mean", "max", "min", "slope")
KEPT, EXCLUDED, FILLED = "kept", "excluded", "filled"


class ConfigError(ValueError):
    """전처리 설정 값 오류 → 400 BAD_REQUEST."""


@dataclass(frozen=True)
class PreprocessConfig:
    steps: tuple[str, ...] = DEFAULT_STEPS
    settle_s: float = 3.0
    outlier_method: str = "sigma"
    outlier_k: float = 4.0
    missing: str = "interpolate"
    resample_hz: float | None = 1.0
    summary: tuple[str, ...] = ("mean",)

    def to_dict(self) -> dict:
        return {"steps": list(self.steps), "settle_s": self.settle_s,
                "outlier": {"method": self.outlier_method, "k": self.outlier_k},
                "missing": self.missing, "resample_hz": self.resample_hz, "summary": list(self.summary)}

    def key(self) -> tuple:
        return tuple(asdict(self).values())

    @classmethod
    def from_dict(cls, d: dict, base: "PreprocessConfig | None" = None) -> "PreprocessConfig":
        """요청 본문 → 설정. 빠진 항목은 base(없으면 기본값)를 쓴다. 값이 틀리면 ConfigError."""
        b = base or cls()
        if not isinstance(d, dict):
            raise ConfigError("설정은 JSON 객체여야 함")
        steps = d.get("steps", list(b.steps))
        if not isinstance(steps, list) or not steps or not all(isinstance(s, str) and s for s in steps):
            raise ConfigError("steps는 Step 이름 1개 이상의 목록")
        settle = d.get("settle_s", b.settle_s)
        if not _num(settle) or not 0 <= settle <= 600:
            raise ConfigError("settle_s는 0~600초")
        out = d.get("outlier", {"method": b.outlier_method, "k": b.outlier_k})
        if not isinstance(out, dict):
            raise ConfigError("outlier는 {method, k}")
        method = out.get("method", b.outlier_method)
        k = out.get("k", b.outlier_k)
        if method not in OUTLIER_METHODS:
            raise ConfigError(f"outlier.method는 {'·'.join(OUTLIER_METHODS)} 중 하나")
        if not _num(k) or not 0 < k <= 20:
            raise ConfigError("outlier.k는 0 초과 20 이하")
        missing = d.get("missing", b.missing)
        if missing not in MISSING_METHODS:
            raise ConfigError(f"missing은 {'·'.join(MISSING_METHODS)} 중 하나")
        hz = d.get("resample_hz", b.resample_hz)
        if hz is not None and (not _num(hz) or not 0 < hz <= 100):
            raise ConfigError("resample_hz는 0 초과 100 이하(끄려면 null)")
        summary = d.get("summary", list(b.summary))
        if not isinstance(summary, list) or not summary or any(s not in SUMMARY_STATS for s in summary):
            raise ConfigError(f"summary는 {'·'.join(SUMMARY_STATS)} 중 1개 이상")
        return cls(tuple(dict.fromkeys(steps)), float(settle), method, float(k), missing,
                   None if hz is None else float(hz), tuple(dict.fromkeys(summary)))


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


@dataclass
class RawPoint:
    ts: datetime
    value: float | None
    step_id: str


@dataclass
class Point:
    ts: datetime
    value: float | None
    step_id: str
    status: str = KEPT
    reason: str | None = None

    def as_dict(self) -> dict:
        return {"ts": iso_ms(self.ts), "value": None if self.value is None else round(self.value, 6),
                "step_id": self.step_id, "status": self.status, "reason": self.reason}


def iso_ms(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _sec(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds()


def mark(points: list[RawPoint], cfg: PreprocessConfig, starts: dict[str, datetime]) -> list[Point]:
    """1~4단계: 원본 점마다 상태·사유. 반환 순서 = 시각 순. starts = Step별 시작 시각(없으면 그 센서의 첫 점)."""
    pts = [Point(p.ts, p.value, p.step_id) for p in sorted(points, key=lambda p: p.ts)]
    own_start: dict[str, datetime] = {}
    for p in pts:
        own_start.setdefault(p.step_id, p.ts)
    selected = set(cfg.steps)
    for p in pts:
        if p.step_id not in selected:
            p.status, p.reason = EXCLUDED, f"Step 제외({p.step_id})"
            continue
        start = starts.get(p.step_id, own_start[p.step_id])
        if _sec(p.ts, start) < cfg.settle_s - 1e-9:
            p.status, p.reason = EXCLUDED, f"안정화 구간(Step 시작 후 {cfg.settle_s:g}초 안)"
    by_step: dict[str, list[Point]] = {}
    for p in pts:
        if p.status == KEPT:
            by_step.setdefault(p.step_id, []).append(p)
    for step_pts in by_step.values():
        _mark_outliers([p for p in step_pts if p.value is not None], cfg)
        _mark_missing(step_pts, cfg)
    return pts


def _mark_outliers(pts: list[Point], cfg: PreprocessConfig) -> None:
    if cfg.outlier_method == "none" or len(pts) < 3:
        return
    vals = [p.value for p in pts]
    k = cfg.outlier_k
    if cfg.outlier_method == "sigma":
        m, sd = statistics.fmean(vals), statistics.stdev(vals)
        lo, hi = m - k * sd, m + k * sd
        why = f"이상치(±{k:g}σ 밖 — 평균 {m:.6g}, σ {sd:.6g})"
    else:
        q1, _, q3 = statistics.quantiles(vals, n=4, method="inclusive")
        iqr = q3 - q1
        lo, hi = q1 - k * iqr, q3 + k * iqr
        why = f"이상치(IQR×{k:g} 밖 — 범위 {lo:.6g}~{hi:.6g})"
    for p in pts:
        if p.value < lo or p.value > hi:
            p.status, p.reason = EXCLUDED, why


def _mark_missing(step_pts: list[Point], cfg: PreprocessConfig) -> None:
    for i, p in enumerate(step_pts):
        if p.value is not None or p.status != KEPT:
            continue
        if cfg.missing == "drop":
            p.status, p.reason = EXCLUDED, "결측 제외"
            continue
        prev = next((q for q in reversed(step_pts[:i]) if q.status == KEPT and q.value is not None), None)
        nxt = next((q for q in step_pts[i + 1:] if q.status == KEPT and q.value is not None), None)
        if prev is None or nxt is None:
            p.status, p.reason = EXCLUDED, "결측(보간할 앞뒤 값 없음)"
            continue
        p.value = _lerp(prev, nxt, p.ts)
        p.status, p.reason = FILLED, "결측 보간(앞뒤 값 선형)"


def _lerp(a: Point, b: Point, t: datetime) -> float:
    span = _sec(b.ts, a.ts)
    if span <= 0:
        return a.value
    return a.value + (b.value - a.value) * _sec(t, a.ts) / span


def series(marked: list[Point], cfg: PreprocessConfig, starts: dict[str, datetime]) -> list[Point]:
    """5단계: 전처리 결과 점(kept·filled만). 리샘플을 켜면 Step마다 공통 격자 위 점."""
    remain = [p for p in marked if p.status in (KEPT, FILLED) and p.value is not None]
    if cfg.resample_hz is None:
        return [Point(p.ts, p.value, p.step_id, p.status, p.reason) for p in remain]
    period = 1.0 / cfg.resample_hz
    tol = 1e-3 + 0.01 * period
    out: list[Point] = []
    by_step: dict[str, list[Point]] = {}
    for p in remain:
        by_step.setdefault(p.step_id, []).append(p)
    for step, pts in by_step.items():
        anchor = starts.get(step, pts[0].ts) + timedelta(seconds=cfg.settle_s)
        k0 = math.ceil(_sec(pts[0].ts, anchor) / period - tol / period)
        k1 = math.floor(_sec(pts[-1].ts, anchor) / period + tol / period)
        for k in range(k0, k1 + 1):
            t = anchor + timedelta(seconds=k * period)
            here = next((q for q in pts if abs(_sec(q.ts, t)) <= tol), None)
            if here is not None:
                out.append(Point(t, here.value, step, here.status, here.reason))
                continue
            a = next((q for q in reversed(pts) if q.ts < t), None)
            b = next((q for q in pts if q.ts > t), None)
            if a is None or b is None:
                continue
            out.append(Point(t, _lerp(a, b, t), step, FILLED, f"리샘플 보간({cfg.resample_hz:g} Hz)"))
    out.sort(key=lambda p: p.ts)
    return out


def summarize(pts: list[Point], stats: tuple[str, ...] | list[str] = SUMMARY_STATS) -> dict[str, float | None]:
    """6단계: 요약값. 점이 없으면 None, 기울기는 2점 이상(시각이 다른)일 때만."""
    vals = [p.value for p in pts if p.value is not None]
    out: dict[str, float | None] = {}
    for s in stats:
        if not vals:
            out[s] = None
        elif s == "mean":
            out[s] = statistics.fmean(vals)
        elif s == "max":
            out[s] = max(vals)
        elif s == "min":
            out[s] = min(vals)
        elif s == "slope":
            out[s] = _slope([(p.ts, p.value) for p in pts if p.value is not None])
    return out


def _slope(xy: list[tuple[datetime, float]]) -> float | None:
    if len(xy) < 2:
        return None
    t0 = xy[0][0]
    xs = [_sec(t, t0) for t, _ in xy]
    ys = [v for _, v in xy]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


@dataclass
class WaferResult:
    marked: list[Point]
    series: list[Point]
    summary: dict[str, float | None] = field(default_factory=dict)


def process(points: list[RawPoint], cfg: PreprocessConfig, starts: dict[str, datetime],
            stats: tuple[str, ...] | list[str] | None = None) -> WaferResult:
    m = mark(points, cfg, starts)
    s = series(m, cfg, starts)
    return WaferResult(m, s, summarize(s, stats or cfg.summary))


def raw_summary(points: list[RawPoint], stats: tuple[str, ...] | list[str]) -> dict[str, float | None]:
    """'원본' 요약 — 전처리 없이 값이 있는 점 전부(모든 Step)."""
    return summarize([Point(p.ts, p.value, p.step_id) for p in sorted(points, key=lambda p: p.ts)
                      if p.value is not None], stats)
