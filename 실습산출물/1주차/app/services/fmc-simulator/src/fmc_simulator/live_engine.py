"""fmc-live 실시간 생성 엔진 — DB·HTTP 없이 시각(ms)만 받아 계약 v0.2 레코드를 만든다(W1-P3-06 §2, 담당 A).

흐름(advance(now_ms) 한 번):
  1. 웨이퍼 시작 시각이 지난 장비마다 웨이퍼 1매(12초 레시피)의 trace 표본을 미리 만들어 '수신 대기열'에 넣는다.
     값 이상(A05~A08)은 이때 그 장비에 주입돼 있는 것 전부(여러 종류 동시 가능, 주입 순서대로) 건다. 주입 때 진행 중인 웨이퍼가 아직 DEP 전이면 그 웨이퍼부터
     (대기열에 있는 주입 시각 이후 표본을 고쳐) 건다 → 주입 뒤 한 주기(15초) 안에 DEP가 시작되는 웨이퍼부터 보인다(W1-P3-06 M).
  2. heartbeat 시각이 지난 것(장비 PC·LINK·수집기)을 만들어 대기열에 넣는다.
  3. 대기열에서 수신 시각 ≤ now 인 것을 꺼낸다. 이때 경로 이상을 건다:
     끊김(path:PC·LINK·COL) = 그 구간을 지나는 레코드는 수집기에 오지 않음, 지연(path:delay) = 통신 구간을 지나는 레코드(trace·equipment_alive·linktest)를 정상보다 delay_lag_s(live.yaml 15초) 늦게 수신(일정한 지연, 도착 간격은 그대로 → '끊김' 아님, event_ts 그대로·손실 없음). 해제하면 아직 안 온 늦은 레코드는 즉시 내보낸다.
     끊김 동안 trace는 스풀(GEM spooling 흉내, 아래)에 쌓고, heartbeat(생존 신호)는 버린다.
     꺼낸 순서(수신 순)대로 수집기 일련번호(collector_seq)·수집 건 ID를 붙여 계약 레코드로 돌려준다.
  4. 스풀(W1-P3-06 I, 기본 켜짐): 끊김이 풀리면(그 장비 trace가 지나는 구간이 모두 살아나면) 쌓인 trace를 원래 발생 순서대로
     다시 보낸다. event_ts는 원래 값, sent_ts·received_ts는 다시 보낸 시각(늦게 온 데이터). 일련번호는 수신 때 매기므로 빈 번호가 없다.
     다시 보낸 레코드에는 계약 밖 표시 필드 spooled=true·spool_delay_s(= 새 수신 − 끊김이 없었으면 받았을 시각, 초)를 붙인다.
     근거: SEMI E30 GEM 스풀링 — 통신 끊김 동안 호스트로 갈 메시지를 설비가 큐에 쌓고 재연결 뒤 호스트가 S6F23으로 보내기/버리기를 지시,
     Stream 1(생존 확인)은 스풀 대상 아님, 꽉 차면 버리기/덮어쓰기(OverWriteSpool)·최대 개수(MaxSpoolCount)는 설비 설정
     (PDF Solutions "GEM Message Spooling Capabilities", 미쓰비시 MELSEC iQ-R GEM 매뉴얼 p.202 — 산출물/최종/FMC/FMC_SECSGEM_학습노트.md §7).
     단순화: S6F23 요청 없이 복구 즉시 보낸다(호스트가 '보내기(RSDC=0)'를 늘 고른 것과 같음), 스풀은 메모리(프로세스 재시작 시 사라짐).

값 모델은 시제품 E(model.js)와 같다: 기대값 = 장비 기준선 + 기울기 × 세정 후 매수, 값 = 기대값 + 웨이퍼 잡음(σ) + 표본 잡음(0.3σ).
이상 신호도 시제품 E FAULTS와 같은 식(σ 단위 크기)이다. 난수는 장비·용도별로 나눠 이상을 넣어도 정상 부분 값은 같다(테스트가 이 성질을 쓴다).
드리프트 이상(A06·A07·A08)은 **웨이퍼마다 1σ 이하씩 서서히** 벗어난다(W1-P3-06 R, 아래 '진행 속도').
Bronze 구간은 계약에 hop_kind가 없어 heartbeat 레코드를 내지 않는다 — Bronze 생존 = 적재 시각(ingested_ts, fmc-tracer와 같은 규칙).
"""

from __future__ import annotations

import hashlib
import heapq
import itertools
import json
import random
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from . import __version__
from .contract import contract_version, make_collect_id, ms_to_ts, producer_fields

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "live.yaml"
GENERATOR_NAME = "fmc-simulator"

# 레코드가 지나는 구간 종류(generate.py PASSES와 같음). 끊김은 이 목록에 그 구간이 있는 레코드에만 걸린다.
PASSES = {
    "trace": ("equipment", "link", "collector"),
    "equipment_alive": ("equipment", "link", "collector"),
    "linktest": ("link", "collector"),
    "collector_alive": ("collector",),
}
HB_HOP_KIND = {"equipment_alive": "equipment", "linktest": "link", "collector_alive": "collector"}
KIND_ORDER = {"trace": 0, "equipment_alive": 1, "linktest": 2, "collector_alive": 3}


# ---------------------------------------------------------------- 이상 신호(시제품 E FAULTS와 같은 식)
# apply(n, svid, v, c): n = 주입 뒤 이 장비에서 영향받은 웨이퍼 수(첫 영향 웨이퍼 = 0), c = 진행 속도 배수(live.yaml drift_rate_scale).
#   세기(시즈닝·수리로 줄어드는 scale)는 1 고정 — 시제품 E에 있던 회복 모델은 옮기지 않았다.
# 진행 속도(W1-P3-06 R): 현장 FDC에서 드리프트성 이상은 한 매에 튀지 않고 여러 매에 걸쳐 벗어난다. 그래서 EWMA·연속 규칙이 있다.
#   드리프트 3종(A06·A07·A08)은 대표 센서가 **웨이퍼마다 1σ 이하씩 누적**으로 벗어나게 계수를 잡았다(c = 1 기준, 아래 표).
#   | 종류 | 대표 센서 | 매당 편차 | 식의 계수 |
#   | A06 | 9701 SPOES_N367 (σ 0.8, 평균 80) | −1.0σ | 1 %/매 |
#   | A07 | 2001 NH3_FLOW (σ 0.3, 평균 80)   | +1.0σ | 0.375 %/매 (첫 매가 그대로 '작은 계단' 1σ) |
#   | A08 | 1004 HTR_PV (σ 0.15)             | +0.8σ | +0.12 ℃/매 (같이 움직이는 1010 HTR_OUT은 −0.3 %/매 = −1.0σ) |
#   판정(fmc-data value_model: 5σ 단발·같은 계통 4σ 2개·EWMA)은 이 속도로 주입 뒤 5매 안팎에 알람을 낸다 → 정상 구간 → 벗어나는
#   과정이 화면 추세에 보인다. 2026-11-28 전에는 첫 매를 6σ로 끌어올려(진행 시작점 h·표본 바닥) 한 매에 튀었다 — 그 장치는 없앴다.
#   A05(Wafer Sliding)는 그 웨이퍼 한 장에서만 일어나는 사건이라 단발 그대로 둔다(5σ 단발 규칙이 잡는 전형).
def _ramp(n: int, k: float, c: float = 1.0) -> float:
    return k * c * (n + 1)


@dataclass(frozen=True)
class ValueFault:
    kind: str
    label: str
    prototype: str  # 시제품 E FAULTS 키
    svids: tuple[int, ...]  # 값이 바뀌는 센서
    apply: Callable[[int, int, float, float], float]
    dep_only: bool = False  # True = DEP 단계 표본에만(웨이퍼 단발 이상)


VALUE_FAULTS: dict[str, ValueFault] = {
    "A05": ValueFault(
        "A05", "Wafer Sliding(웨이퍼 단발 이상) — 첫 영향 웨이퍼 1매만 Vrms·Load↓ 반사파↑", "sliding",
        (1001, 1012, 1006),
        lambda n, s, v, c: v if n != 0 else v + {1001: -5.0, 1012: -1.0, 1006: 1.5}.get(s, 0.0),
        dep_only=True),
    "A06": ValueFault(
        "A06", "OES 창 오염(센서 이상) — 창에 막이 쌓이듯 N 367 세기가 매마다 1%(−1σ)씩 서서히 줄어듦(최저 55%)", "oes",
        (9701,),
        lambda n, s, v, c: v * max(0.55, 1 - 0.01 * c * (n + 1)) if s == 9701 else v),
    "A07": ValueFault(
        "A07", "MFC 이상 — NH3 유량 실측이 첫 매에 작은 계단(+1σ)으로 벗어난 뒤 매마다 +0.375%(+1σ)씩 드리프트", "mfc",
        (2001,),
        lambda n, s, v, c: v * (1 + _ramp(n, 0.00375, c)) if s == 2001 else v),
    "A08": ValueFault(
        "A08", "온도 제어 이상 — 히터 온도↑·히터 출력↓가 매마다 +0.12 ℃(+0.8σ)·−0.3 %(−1σ)씩 서서히 어긋남", "temp_ctrl",
        (1004, 1010),
        lambda n, s, v, c: v + _ramp(n, 0.12, c) if s == 1004 else (v - _ramp(n, 0.3, c) if s == 1010 else v)),
    # 아래는 W1-P3-06 §3-2 목록 밖의 추가 종류(시제품 E의 나머지 값 이상). 시연 줄에 꼭 넣을 필요는 없다.
    # 시제품 E 계수 그대로(chamber 첫 매 Vrms +1.25σ) — 이미 느린 드리프트라 속도만 drift_rate_scale로 같이 받는다.
    "chamber": ValueFault(
        "chamber", "챔버 상태 이상(막 누적 가속, 드리프트)", "chamber",
        (1001, 1012, 1013, 1010, 1011),
        lambda n, s, v, c: v + {1001: 0.5, 1012: 0.15, 1013: -0.09, 1010: 0.5, 1011: 0.15}.get(s, 0.0) * c * (n + 1)),
    "heater_aging": ValueFault(
        "heater_aging", "히터 열화(출력만 상승)", "heater_aging",
        (1010,), lambda n, s, v, c: v + _ramp(n, 0.12, c) if s == 1010 else v),
    "leak": ValueFault(
        "leak", "리크(APC 열림·N 367·압력 상승)", "leak",
        (1011, 9701, 1003), lambda n, s, v, c: v + {1011: 0.6, 9701: 1.2, 1003: 0.004}.get(s, 0.0)),
    "rf_match": ValueFault(
        "rf_match", "RF 매처 이상(반사파 상승·Tune 변화)", "rf_match",
        (1006, 1013),
        lambda n, s, v, c: v + _ramp(n, 0.25, c) if s == 1006 else (v + _ramp(n, 0.12, c) if s == 1013 else v)),
}

# 경로 이상: 어느 구간 종류가 끊기나 / 지연인가. COL은 같은 수집기를 쓰는 장비 전부에 걸린다.
PATH_FAULTS: dict[str, dict[str, Any]] = {
    "path:PC": {"label": "장비 PC 무응답 — trace·equipment_alive 끊김", "hop_kind": "equipment", "mode": "down"},
    "path:LINK": {"label": "통신(LINK) 끊김 — trace·equipment_alive·linktest 끊김", "hop_kind": "link", "mode": "down"},
    "path:COL": {"label": "수집기 장애 — 같은 수집기의 장비 전부 수신 없음", "hop_kind": "collector", "mode": "down"},
    "path:delay": {"label": "통신 지연 — 통신 구간 레코드 수신 +15초(늦게 도착 = 지연)", "hop_kind": "link", "mode": "delay"},
}
SPEC_KINDS = ["A05", "A06", "A07", "A08", "path:LINK", "path:PC", "path:COL", "path:delay"]

# 스풀 기본값 — config/live.yaml의 spool로 바꾼다(spool: true|false 또는 표)
SPOOL_DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "max_records": 10_000,          # 장비마다 쌓을 수 있는 trace 수(MaxSpoolCount 흉내)
    "overflow": "drop_oldest",      # 꽉 차면: drop_oldest = 가장 오래된 것을 버림(OverWriteSpool=1) / drop_newest = 새 것을 버림(=0)
    "flush_rate_per_s": 1000,       # 복구 뒤 다시 보내는 속도(건/초)
}
SPOOL_OVERFLOW = ("drop_oldest", "drop_newest")


def kind_label(kind: str) -> str:
    return VALUE_FAULTS[kind].label if kind in VALUE_FAULTS else PATH_FAULTS[kind]["label"]


# ---------------------------------------------------------------- 설정
def load_config(path: str | Path | None = None) -> dict[str, Any]:
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def config_sha256(cfg: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _rng(seed: int, *parts: str) -> random.Random:
    return random.Random("|".join([str(seed), *parts]))  # str 시드 → PYTHONHASHSEED와 무관하게 재현


def equipment_baselines(cfg: dict[str, Any]) -> dict[str, dict[int, float]]:
    """장비별 실제 기준선(DEP 값) — 시제품 E makeTrueBase: 평균 + 0.7σ × N(0,1), EQP-05 히터 출력 +4.5σ."""
    var = cfg["equipment_variation"]
    out: dict[str, dict[int, float]] = {}
    for eq in cfg["equipment"]:
        rng = _rng(cfg["seed"], eq["id"], "baseline")
        b = {int(s["svid"]): float(s["mean"]) + float(var["base_sd_factor"]) * float(s["sd"]) * rng.gauss(0, 1)
             for s in cfg["sensors"]}
        for svid, k in (var.get("offsets_sd", {}).get(eq["id"]) or {}).items():
            sd = next(float(s["sd"]) for s in cfg["sensors"] if int(s["svid"]) == int(svid))
            b[int(svid)] += float(k) * sd
        out[eq["id"]] = b
    return out


def spool_settings(cfg: dict[str, Any], enabled: bool | None = None) -> dict[str, Any]:
    """cfg['spool'](bool 또는 표)을 기본값과 합친다. enabled가 주어지면 그것으로 켜고 끈다(명령줄·환경 변수)."""
    raw = cfg.get("spool", True)
    if isinstance(raw, bool):
        raw = {"enabled": raw}
    s = {**SPOOL_DEFAULTS, **(raw or {})}
    if enabled is not None:
        s["enabled"] = bool(enabled)
    s["enabled"] = bool(s["enabled"])
    s["max_records"] = int(s["max_records"])
    s["flush_rate_per_s"] = float(s["flush_rate_per_s"])
    if s["overflow"] not in SPOOL_OVERFLOW:
        raise ValueError(f"spool.overflow는 {SPOOL_OVERFLOW} 중 하나: {s['overflow']}")
    if s["max_records"] < 1 or s["flush_rate_per_s"] <= 0:
        raise ValueError("spool.max_records ≥ 1, spool.flush_rate_per_s > 0")
    return s


def expected_value(sensor: dict[str, Any], base: float, since: int) -> float:
    """기대값 = 장비 기준선 + 기울기 × 세정 후 매수(시제품 E expected())."""
    return base + float(sensor.get("slope", 0.0)) * since


# ---------------------------------------------------------------- 내부 레코드
@dataclass
class Raw:
    kind: str  # trace | equipment_alive | linktest | collector_alive
    equipment_id: str
    true_ms: int
    event_ms: int
    sent_ms: int
    recv_ms: int
    fields: dict[str, Any] = field(default_factory=dict)
    delayed: bool = False
    spooled: bool = False  # 스풀에서 다시 보낸 레코드
    orig_recv_ms: int | None = None  # 끊김이 없었으면 받았을 시각(처음 스풀에 넣을 때 기록)
    emitted: bool = False  # 수집기가 받아 레코드로 내보냄(진행 중 웨이퍼 주입 때 이미 나간 표본은 고치지 않는다)


@dataclass
class WaferCtx:
    """장비의 마지막(진행 중일 수 있는) 웨이퍼 — 주입 때 아직 DEP 전이면 이 표본들을 고친다."""
    dep_ms: int  # DEP 시작 시각
    wafer_id: str
    samples: list[tuple[Raw, int, str, float]]  # (레코드, svid, step_id, 이상 전 값) — 기준선 식 단계만


@dataclass
class EqState:
    cfg: dict[str, Any]
    index: int
    since: int  # 이 챔버가 세정 뒤 처리한 웨이퍼 수(다음 웨이퍼의 값)
    next_wafer_ms: int
    lot_id: str | None = None
    slot_no: int = 0
    wafer_id: str | None = None
    step_id: str | None = None
    sample_no: int = 0
    seq: int = 0  # 수집기 일련번호(이 장비 기준 마지막 번호)
    wafers: int = 0  # 이 프로세스에서 시작한 웨이퍼 수
    next_hb: dict[str, int] = field(default_factory=dict)
    cur: WaferCtx | None = None  # 마지막으로 만든 웨이퍼


@dataclass
class Injection:
    equipment_id: str
    kind: str
    since_ms: int
    wafer_n: int = 0  # 값 이상: 영향받은 웨이퍼 수
    first_wafer_id: str | None = None  # 값 이상: 첫 영향 웨이퍼


class LiveEngine:
    """시각만 받아 레코드를 만드는 순수 엔진. 스레드 안전은 호출하는 쪽(live_main)이 lock으로 맞춘다."""

    def __init__(self, cfg: dict[str, Any] | None = None, start_ms: int = 0,
                 initial_seq: dict[str, int] | None = None, seed: int | None = None, spool: bool | None = None):
        self.cfg = cfg if cfg is not None else load_config()
        if seed is not None:
            self.cfg = {**self.cfg, "seed": seed}
        self.period_ms = int(float(self.cfg["wafer_period_s"]) * 1000)
        self.sensors = self.cfg["sensors"]
        self.sensor_by_svid = {int(s["svid"]): s for s in self.sensors}
        self.base = equipment_baselines(self.cfg)
        self.eq_cfg = {e["id"]: e for e in self.cfg["equipment"]}
        self.ver = contract_version()
        sha = config_sha256(self.cfg)
        self.source = {"kind": "simulator", "name": GENERATOR_NAME, "version": __version__,
                       "ref": f"seed={self.cfg['seed']};config={sha[:12]};mode=live"}
        self.fields = {rt: producer_fields(rt) for rt in ("trace", "heartbeat")}
        self.now_ms = start_ms
        self.start_ms = start_ms
        self.injections: list[Injection] = []
        self.pending: list[tuple[int, int, Raw]] = []
        self._tie = itertools.count()
        self.dropped: dict[str, int] = {}
        n = len(self.cfg["equipment"])
        hb_iv = self.cfg["heartbeat_interval_s"]
        self.eq: dict[str, EqState] = {}
        for i, e in enumerate(self.cfg["equipment"]):
            off = i * self.period_ms // n  # 장비마다 15/8초씩 엇갈림
            st = EqState(cfg=e, index=i, since=int(e.get("initial_wafers_since_clean", 0)),
                         next_wafer_ms=start_ms + off, seq=(initial_seq or {}).get(e["id"], 0))
            st.next_hb = {k: start_ms + off % int(float(v) * 1000) for k, v in hb_iv.items()}
            self.eq[e["id"]] = st
        self.val_rng = {e: _rng(self.cfg["seed"], e, "value") for e in self.eq}
        self.lat_rng = {e: _rng(self.cfg["seed"], e, "latency") for e in self.eq}
        self.hb_rng = {e: _rng(self.cfg["seed"], e, "heartbeat") for e in self.eq}
        # 스풀 — 장비마다 큐. 난수는 따로 둬서 스풀을 켜고 꺼도 정상 레코드의 지연 난수가 바뀌지 않게
        self.spool_cfg = spool_settings(self.cfg, spool)
        self.spool: dict[str, deque[Raw]] = {e: deque() for e in self.eq}
        self.spool_rng = {e: _rng(self.cfg["seed"], e, "spool") for e in self.eq}
        self.spool_in = {e: 0 for e in self.eq}  # 스풀에 넣은 누적 건수
        self.spool_overflow = {e: 0 for e in self.eq}  # 꽉 차서 버린 누적 건수
        self.spool_out = {e: 0 for e in self.eq}  # 다시 보내 수집기가 받은 누적 건수
        self.last_flush: dict[str, dict[str, Any]] = {}  # 장비별 마지막 재전송
        self.last_flush_any: dict[str, Any] | None = None
        # 드리프트 진행 속도 배수(W1-P3-06 R). 1 = 설계값(대표 센서 매당 1σ 이하), 올리면 그만큼 빨리 벗어난다(빠른 시연)
        self.drift_scale = float(self.cfg.get("drift_rate_scale", 1.0))
        if self.drift_scale <= 0:
            raise ValueError(f"drift_rate_scale는 0 초과: {self.drift_scale:g}")
        # path:delay 일정 지연(초) — 통신 구간을 지나는 레코드를 정상보다 이만큼 늦게 받는다. 도착 간격은 그대로라 '끊김'이 아니다.
        # 기본 15 > linktest 기대 주기 10초(통신 구간에서 수신−발생 지연이 기대 주기를 넘어야 지연 규칙이 본다).
        # 0 초과, 붙잡히는 신호 중 가장 짧은 기대 주기(equipment_alive 5초)의 5배(25초) 미만 — 그 이상이면 공백이 5배라 '끊김'으로 보인다.
        # 2026-11-28: 묶음 방출(delay_batch_s) 방식은 지연↔정상이 깜빡여 일정 지연으로 되돌림
        held_iv = [float(hb_iv["linktest"]), float(hb_iv["equipment_alive"])]
        hi_ms = 5 * min(held_iv) * 1000
        self.delay_lag_ms = int(float(self.cfg.get("delay_lag_s", 15)) * 1000)
        if not (0 < self.delay_lag_ms < hi_ms):
            raise ValueError(f"delay_lag_s는 0 초과·장비 PC 기대 주기의 5배({hi_ms / 1000:g}초) 미만: {self.delay_lag_ms / 1000:g}")
        dep_off, t_off = 0, 0
        for step in self.cfg["recipe"]["steps"]:
            if step["step_id"] == "DEP":
                dep_off = t_off
                break
            t_off += int(float(step["duration_s"]) * 1000)
        self.dep_offset_ms = dep_off

    # ------------------------------------------------------------ 주입·해제
    def inject(self, equipment_id: str, kind: str, now_ms: int | None = None) -> Injection:
        if equipment_id not in self.eq:
            raise ValueError(f"모르는 장비: {equipment_id}")
        if kind not in VALUE_FAULTS and kind not in PATH_FAULTS:
            raise ValueError(f"모르는 주입 종류: {kind}")
        at = self.now_ms if now_ms is None else now_ms
        # 한 장비에 값 이상(A05~A08 …)·경로 이상이 여러 종류 함께 걸린다. 같은 종류를 다시 주입하면 그 주입만 새로(시작 시각·영향 웨이퍼 수 초기화)
        self.injections = [j for j in self.injections if not (j.equipment_id == equipment_id and j.kind == kind)]
        inj = Injection(equipment_id, kind, at)
        self.injections.append(inj)
        if kind in VALUE_FAULTS:
            self._apply_in_progress(inj)
        return inj

    def clear(self, equipment_id: str | None = None, kind: str | None = None) -> int:
        """해제. kind를 주면 그 종류 주입만(장비를 같이 주면 그 장비의 것만 — path:COL도 주입한 장비 id로),
        장비만 주면 그 장비 전부, 둘 다 없으면 전체. 지운 건수를 돌려준다."""
        before = len(self.injections)
        held_eqs = {j.equipment_id for j in self.injections if j.kind == "path:delay"}
        self.injections = [j for j in self.injections
                           if not ((equipment_id is None or j.equipment_id == equipment_id)
                                   and (kind is None or j.kind == kind))]
        released = held_eqs - {j.equipment_id for j in self.injections if j.kind == "path:delay"}
        if released:  # 늦게 오도록 잡아 둔 레코드는 해제 즉시 한꺼번에 내보낸다(예약 시각을 지키지 않음)
            self.pending = [(min(t, self.now_ms) if r.delayed and r.equipment_id in released else t, tie, r)
                            for t, tie, r in self.pending]
            for _, _, r in self.pending:
                if r.delayed and r.equipment_id in released:
                    r.recv_ms = min(r.recv_ms, self.now_ms)
            heapq.heapify(self.pending)
        return before - len(self.injections)

    def affected_equipment(self, inj: Injection) -> list[str]:
        if inj.kind == "path:COL":
            col = self.eq_cfg[inj.equipment_id]["collector_id"]
            return [e for e, c in self.eq_cfg.items() if c["collector_id"] == col]
        return [inj.equipment_id]

    def _value_faults(self, eq_id: str) -> list[Injection]:
        """그 장비에 걸린 값 이상 전부(주입 순서)."""
        return [j for j in self.injections if j.equipment_id == eq_id and j.kind in VALUE_FAULTS]

    def _down_hops(self, eq_id: str) -> set[str]:
        out = set()
        for j in self.injections:
            p = PATH_FAULTS.get(j.kind)
            if p and p["mode"] == "down" and eq_id in self.affected_equipment(j):
                out.add(p["hop_kind"])
        return out

    def _delay_inj(self, eq_id: str) -> Injection | None:
        return next((j for j in self.injections if j.kind == "path:delay" and j.equipment_id == eq_id), None)

    # ------------------------------------------------------------ 값 이상 적용
    def _fault_value(self, vf: ValueFault, n: int, svid: int, step_id: str, v: float) -> float:
        """이상 전 값 v에 이상을 건다(진행 속도 배수 drift_rate_scale를 넘긴다)."""
        if vf.dep_only and step_id != "DEP":
            return v
        return vf.apply(n, svid, v, self.drift_scale)

    def _apply_in_progress(self, inj: Injection) -> None:
        """주입 때 진행 중인 웨이퍼가 아직 DEP 전이면 그 웨이퍼부터 건다 — 주입 시각 이후 표본 중 아직 안 나간 것만 고친다."""
        st = self.eq[inj.equipment_id]
        ctx = st.cur
        if ctx is None or inj.since_ms > ctx.dep_ms:
            return
        vf = VALUE_FAULTS[inj.kind]
        for r, svid, step_id, clean in ctx.samples:
            if r.true_ms < inj.since_ms or r.emitted:
                continue
            r.fields["value"] = round(max(0.0, self._fault_value(vf, 0, svid, step_id, clean)), 4)
        inj.wafer_n = 1
        inj.first_wafer_id = ctx.wafer_id

    # ------------------------------------------------------------ 생성
    def _push(self, r: Raw) -> None:
        heapq.heappush(self.pending, (r.recv_ms, next(self._tie), r))

    def _gen_wafer(self, st: EqState, t0: int) -> None:
        cfg, e = self.cfg, st.cfg
        rec_cfg = cfg["recipe"]
        eq_id = e["id"]
        skew = int(e["clock_skew_ms"])
        clean_every = int(cfg["clean_every_wafers"])
        if st.since >= clean_every:  # Lot 사이 반송 시간에 세정 끝(단순화) → 세정 후 매수 0
            st.since = 0
        if st.lot_id is None or st.since == 0:
            # Lot 시작 = 세정 직후. 처음 시작이 Lot 중간이면 Lot 시작 시각을 거꾸로 계산해 ID를 만든다(재시작해도 겹치지 않게 시각으로)
            lot_start = t0 - st.since * self.period_ms
            stamp = datetime.fromtimestamp(lot_start / 1000, tz=timezone.utc).strftime("%y%m%d%H%M%S")
            st.lot_id = f"LOT-{eq_id.replace('EQP-', '')}-{stamp}"
        st.slot_no = st.since + 1  # 세정 주기 = Lot(25매)
        st.wafer_id = f"{st.lot_id}-W{st.slot_no:02d}"
        since = st.since
        dep_ms = t0 + self.dep_offset_ms
        # 걸린 값 이상 전부. 주입 전에 이미 DEP에 들어간 웨이퍼(루프가 늦게 만든 경우)는 그 이상만 다음 웨이퍼부터
        faults = [j for j in self._value_faults(eq_id) if dep_ms >= j.since_ms]
        vr, lr = self.val_rng[eq_id], self.lat_rng[eq_id]
        nz = cfg["noise"]
        buf_lo, buf_hi = cfg["latency_ms"]["send_buffer"]
        lnk_lo, lnk_hi = cfg["latency_ms"]["link"]
        # 웨이퍼 잡음은 센서마다 한 번(웨이퍼 요약값이 σ만큼 흩어짐)
        wafer_noise = {int(s["svid"]): vr.gauss(0.0, float(s["sd"]) * float(nz["wafer_sd_factor"])) for s in self.sensors}
        active = [(j, VALUE_FAULTS[j.kind], j.wafer_n) for j in faults]  # (주입, 이상 정의, 영향 웨이퍼 수)
        ctx = WaferCtx(dep_ms=dep_ms, wafer_id=st.wafer_id, samples=[])
        # 표본 시각: 단계 시작부터 센서 주기마다(단계 시작에 1개는 꼭)
        samples: list[tuple[int, int, str, dict[str, Any]]] = []  # (시각, step_no, step_id, sensor)
        t = t0
        for step_no, step in enumerate(rec_cfg["steps"], start=1):
            dur = int(float(step["duration_s"]) * 1000)
            for s in self.sensors:
                iv = int(1000 / float(s["sampling_hz"]))
                k = 0
                while k * iv < dur:
                    samples.append((t + k * iv, step_no, step["step_id"], s))
                    k += 1
            t += dur
        # 같은 시각 표본은 같은 표본 번호(SMPLN)
        times = sorted({x[0] for x in samples})
        smpl = {tm: st.sample_no + i + 1 for i, tm in enumerate(times)}
        st.sample_no += len(times)
        samples.sort(key=lambda x: (x[0], int(x[3]["svid"])))
        for tm, step_no, step_id, s in samples:
            svid = int(s["svid"])
            sp = s.get("setpoint") or {}
            exp = clean = None
            if step_id in sp:  # 고정 설정값 단계(꺼짐이면 0 그대로)
                v = float(sp[step_id])
                if v != 0.0:
                    v += vr.gauss(0.0, float(s["sd"]))
            else:  # 기준선 식 단계 — 이상은 여기에만 건다(주입 시각 이후 표본만)
                exp = expected_value(s, self.base[eq_id][svid], since)
                v = clean = exp + wafer_noise[svid] + vr.gauss(0.0, float(s["sd"]) * float(nz["sample_sd_factor"]))
                # 이상이 겹치면 주입 순서대로 차례로 건다. 서로 다른 센서면 독립이고, 같은 센서를 건드리면
                # 앞 이상이 만든 값 위에 뒤 이상이 다시 걸린다(곱·가산 모두 순서 고정 → 결과가 결정적)
                for j, vf, fn in active:
                    if tm >= j.since_ms:
                        v = self._fault_value(vf, fn, svid, step_id, v)
            v = max(0.0, v)
            buf = lr.randint(buf_lo, buf_hi)
            lat = lr.randint(lnk_lo, lnk_hi)
            raw = Raw(
                kind="trace", equipment_id=eq_id, true_ms=tm, event_ms=tm + skew, sent_ms=tm + skew + buf,
                recv_ms=tm + buf + lat,
                fields={
                    "link_id": e["link_id"], "chamber_id": rec_cfg["chamber_id"], "svid": svid,
                    "sensor_name": s["name"], "value": round(v, 4), "unit": s["unit"],
                    "lot_id": st.lot_id, "wafer_id": st.wafer_id, "slot_no": st.slot_no,
                    "recipe_id": rec_cfg["recipe_id"], "step_id": step_id, "step_no": step_no,
                    "wafers_since_clean": since, "layer_no": None,
                    "trace_id": rec_cfg.get("trace_id"), "sample_no": smpl[tm],
                },
            )
            self._push(raw)
            if exp is not None:
                ctx.samples.append((raw, svid, step_id, clean))
        st.cur = ctx
        for j in faults:
            if j.first_wafer_id is None:
                j.first_wafer_id = st.wafer_id
            j.wafer_n += 1
        st.since += 1
        st.wafers += 1

    def _gen_heartbeat(self, st: EqState, kind: str, t: int) -> None:
        e = st.cfg
        rng = self.hb_rng[e["id"]]
        buf_lo, buf_hi = self.cfg["latency_ms"]["send_buffer"]
        lnk_lo, lnk_hi = self.cfg["latency_ms"]["link"]
        skew = int(e["clock_skew_ms"])
        buf = rng.randint(buf_lo, buf_hi)
        lat = rng.randint(lnk_lo, lnk_hi)
        if kind == "equipment_alive":  # 설비 시계, 통신 구간을 거쳐 옴
            ev, se, rc = t + skew, t + skew + buf, t + buf + lat
        elif kind == "linktest":  # 수집기 시계, 왕복
            ev, se, rc = t, t, t + 2 * lat
        else:  # collector_alive — 수집기 자기 신호
            ev, se, rc = t, t, t
        hop_kind = HB_HOP_KIND[kind]
        hop_id = {"equipment": e["id"], "link": e["link_id"], "collector": e["collector_id"]}[hop_kind]
        self._push(Raw(kind=kind, equipment_id=e["id"], true_ms=t, event_ms=ev, sent_ms=se, recv_ms=rc,
                       fields={"hop_id": hop_id, "hop_kind": hop_kind, "hb_kind": kind,
                               "expected_interval_s": self.cfg["heartbeat_interval_s"][kind]}))

    def _record(self, r: Raw) -> dict[str, Any]:
        st = self.eq[r.equipment_id]
        st.seq += 1
        col = st.cfg["collector_id"]
        rtype = "trace" if r.kind == "trace" else "heartbeat"
        rec = {
            "schema_version": self.ver, "record_type": rtype,
            "collect_id": make_collect_id(r.equipment_id, col, st.seq),
            "equipment_id": r.equipment_id, "collector_id": col, "collector_seq": st.seq,
            "event_ts": ms_to_ts(r.event_ms), "sent_ts": ms_to_ts(r.sent_ms), "received_ts": ms_to_ts(r.recv_ms),
            "is_simulated": True, "source": dict(self.source), "received_ts_basis": "collector",
            **r.fields,
        }
        out = {k: rec[k] for k in self.fields[rtype]}
        r.emitted = True
        if r.spooled:  # 계약 밖 표시 필드(소비자는 모르는 필드를 무시 — schema additionalProperties: true)
            out["spooled"] = True
            out["spool_delay_s"] = round((r.recv_ms - (r.orig_recv_ms or r.recv_ms)) / 1000, 3)
            self.spool_out[r.equipment_id] += 1
        return out

    # ------------------------------------------------------------ 스풀
    def _spool_put(self, r: Raw) -> None:
        q = self.spool[r.equipment_id]
        if r.orig_recv_ms is None:
            r.orig_recv_ms = r.recv_ms
        if not r.spooled:  # 처음 쌓는 것만 센다(다시 보내던 중 또 끊겨 되돌아온 것은 제외)
            self.spool_in[r.equipment_id] += 1
        if len(q) >= self.spool_cfg["max_records"]:
            self.spool_overflow[r.equipment_id] += 1
            if self.spool_cfg["overflow"] == "drop_newest":
                return
            q.popleft()
        q.append(r)

    def _trace_blocked(self, eq_id: str) -> bool:
        return bool(self._down_hops(eq_id) & set(PASSES["trace"]))

    def _flush_ready(self, t_flush: int) -> None:
        """끊김이 풀린 장비의 스풀을 t_flush부터 flush_rate_per_s 속도로 다시 보낸다(원래 발생 순서)."""
        lnk_lo, lnk_hi = self.cfg["latency_ms"]["link"]
        gap = 1000.0 / self.spool_cfg["flush_rate_per_s"]
        for eq_id, q in self.spool.items():
            if not q or self._trace_blocked(eq_id):
                continue
            items = sorted(q, key=lambda r: (r.true_ms, r.fields.get("svid", 0)))
            q.clear()
            skew = int(self.eq[eq_id].cfg["clock_skew_ms"])
            lat = self.spool_rng[eq_id].randint(lnk_lo, lnk_hi)  # 한 묶음은 같은 지연 → 수신 순서 = 발생 순서
            for i, r in enumerate(items):
                t_send = t_flush + int(i * gap)
                r.sent_ms = t_send + skew
                r.recv_ms = t_send + lat
                r.spooled = True
                r.delayed = False  # 그때 path:delay가 걸려 있으면 다시 늦춘다
                self._push(r)
            info = {
                "equipment_id": eq_id, "count": len(items),
                "seconds": round((items[-1].recv_ms - items[0].recv_ms) / 1000, 3),
                "at": ms_to_ts(t_flush),
                "oldest_event_ts": ms_to_ts(items[0].event_ms),
                "max_delay_s": round(max(r.recv_ms - (r.orig_recv_ms or r.recv_ms) for r in items) / 1000, 3),
            }
            self.last_flush[eq_id] = info
            self.last_flush_any = info

    def advance(self, now_ms: int) -> list[dict[str, Any]]:
        """now_ms까지 생성하고, 수신 시각이 now_ms 이하인 레코드를 수신 순으로 돌려준다."""
        prev_ms = self.now_ms  # 직전 advance 시각 — 그 뒤에 해제됐으면 이 시각부터 다시 보낸다
        self.now_ms = now_ms
        hb_iv = self.cfg["heartbeat_interval_s"]
        for st in self.eq.values():
            while st.next_wafer_ms <= now_ms:
                self._gen_wafer(st, st.next_wafer_ms)
                st.next_wafer_ms += self.period_ms
            for kind, iv in hb_iv.items():
                step = int(float(iv) * 1000)
                while st.next_hb[kind] <= now_ms:
                    self._gen_heartbeat(st, kind, st.next_hb[kind])
                    st.next_hb[kind] += step
        if self.spool_cfg["enabled"]:
            self._flush_ready(prev_ms)
        out: list[dict[str, Any]] = []
        while self.pending and self.pending[0][0] <= now_ms:
            _, _, r = heapq.heappop(self.pending)
            passes = PASSES[r.kind]
            if self._down_hops(r.equipment_id) & set(passes):  # 끊긴 구간을 지나는 레코드는 수집기에 오지 않는다
                if r.kind == "trace" and self.spool_cfg["enabled"]:  # 설비 쪽 스풀에 쌓는다(생존 신호는 쌓지 않음)
                    self._spool_put(r)
                    continue
                self.dropped[r.equipment_id] = self.dropped.get(r.equipment_id, 0) + 1
                continue
            dj = self._delay_inj(r.equipment_id) if "link" in passes and not r.delayed else None
            if dj is not None:  # 정상 수신 시각보다 delay_lag_ms 늦게(event_ts는 그대로, 손실 없음)
                r.recv_ms += self.delay_lag_ms
                r.delayed = True
                self._push(r)
                continue
            out.append(self._record(r))
        return out

    # ------------------------------------------------------------ 상태
    def state(self) -> dict[str, Any]:
        return {
            "wafer_period_s": self.period_ms // 1000,
            "drift_rate_scale": self.drift_scale,
            "injected": [
                {"equipment_id": j.equipment_id, "kind": j.kind, "since": ms_to_ts(j.since_ms),
                 "label": kind_label(j.kind),
                 **({"affected_equipment": self.affected_equipment(j)} if j.kind == "path:COL" else {}),
                 **({"wafers_since_inject": j.wafer_n, "first_wafer_id": j.first_wafer_id}
                    if j.kind in VALUE_FAULTS else {})}
                for j in self.injections],
            "equipment": [
                {"equipment_id": e, "lot_id": st.lot_id, "wafer_id": st.wafer_id, "slot_no": st.slot_no,
                 "wafers_since_clean": max(st.since - 1, 0) if st.wafer_id else st.since,
                 "link_id": st.cfg["link_id"], "collector_id": st.cfg["collector_id"],
                 "collector_seq": st.seq,
                 "spool_pending": len(self.spool[e]), "spool_buffered_total": self.spool_in[e],
                 "spool_flushed_total": self.spool_out[e], "spool_overflow_dropped": self.spool_overflow[e],
                 "last_flush": self.last_flush.get(e)}
                for e, st in self.eq.items()],
            "spool": {**self.spool_cfg, "pending_total": sum(len(q) for q in self.spool.values())},
            "last_flush": self.last_flush_any,
            "kinds": [{"kind": k, "label": kind_label(k), "in_spec": k in SPEC_KINDS}
                      for k in SPEC_KINDS + [k for k in VALUE_FAULTS if k not in SPEC_KINDS]],
        }
