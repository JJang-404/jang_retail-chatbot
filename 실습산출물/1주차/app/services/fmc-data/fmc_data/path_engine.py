"""수집 경로 판정 엔진 — Bronze 관측값(heartbeat·trace 적재 시각)으로 판정 시각의 구간 상태와 원인 구간을 낸다.

판정 규칙은 ``judge.py``(트레이서 그대로). 이 모듈은 트레이서 ``replay.run``의 한 주기 판정 부분을 옮긴 것이다.
출처(J-6 복사 후 수정): 산출물/services/fmc-tracer/src/fmc_tracer/replay.py ``run()`` 안 설비별 루프
  — 보정 ②(관측점 쪽 구간이 다시 살아난 시각부터 경과를 셈)·되튐 방지 이력 초기화·diagnose 호출을 같은 순서로 옮겼다.
수정:
  · DB를 매 주기 다시 읽는 대신, 적재 시각(ingested_ts) 순으로 정렬한 관측 행에서 "그 주기까지 적재된 행의 최대 수신 시각"을 계산한다.
    트레이서도 주기 t에 적재된 행(ingested_ts ≤ t)의 max(received_ts)를 읽으므로 같은 값이다.
  · 조회 API는 상태를 저장하지 않는다(쓰기 경로 없음 — 계약). 요청마다 판정 창(FMC_JUDGE_WINDOW_S)의 주기들을 처음부터 다시 돌려
    되튐 방지·보정 ② 이력을 재구성한다. 주기 격자 = 그 실행의 첫 적재 시각 + k × FMC_STEP_S(적재 Job 주기와 같음).
  · 판정 시각이 격자 위가 아니면(wall 시계) 마지막으로 판정 시각에서 한 번 더 판정한다.
  · 늦게 도착(2026-11-28, 정본 FMC-F001-AC1 보충·계약 0.3.0 latency_s): 구간의 수신 지연(received_ts − event_ts) 최근
    FMC_LATENCY_N(5)건 중앙값에서 기준 지연(아래)을 뺀 값이 기대 주기 × FMC_LATENCY_X(1.0)를 넘으면 그 주기의 순간 상태를
    ok → delayed로만 올린다(끊김으로 올리거나 끊김을 낮추지 않음). 일정하게 늦게 오는 통신(fmc-live path:delay +15초)은 도착 간격이
    정상이라 경과 시간 규칙으로는 안 보이기 때문이다. 이미 지연인 구간은 가장 최근 1건만 늦어도 지연을 유지한다(지연이 시작될 때
    첫 늦은 레코드 전 침묵 → 중앙값이 따라잡기까지 정상으로 깜박이지 않게). 복귀는 기존 되튐 방지(연속 FMC_RECOVER_K번 ok) 그대로.
    기준 지연 = 판정 창 안 그 구간 '최근 N건 중앙값'의 그 주기까지 최소값 — 장비 시계 오차(clock_skew, fmc-live ±2초)처럼
    일정한 차이를 빼서 시계가 늦은 장비가 정상 때 지연으로 보이지 않게 한다(FMC_LATENCY_BASELINE=0이면 빼지 않음).
    지연이 '늦게 도착'만으로 난 구간은 조용한 것이 아니라서 보정 ①(관측점 쪽 구간 생존 확인)·보정 ②(다시 살아난 시각)를 쓰지 않는다
    — 쓰면 통신이 늦기만 해도 '확인 중(pending)'으로 미뤄진다.
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .judge import DELAYED, DOWN, OK, PENDING, UNKNOWN, Diagnosis, HopState, PathSpec, Rules, diagnose, raw_state

KIND_ORDER = {"sensor_controller": 0, "equipment": 1, "link": 2, "collector": 3}
LABELS = {"sensor_controller": "센서 제어기", "equipment": "장비 PC", "link": "통신", "collector": "수집기",
          "stage": "Bronze 적재"}
OWNERS = {"sensor_controller": "설비 담당", "equipment": "설비 담당", "link": "네트워크 담당",
          "collector": "수집 서버 담당", "stage": "데이터 적재 담당"}
SEVERITY = {OK: 0, UNKNOWN: 0, PENDING: 1, DELAYED: 2, DOWN: 3}


@dataclass
class HopSeries:
    """구간 하나의 관측 — (적재 시각, 수신 시각, 기대 주기[, 발생 시각]) 를 적재 시각 순으로.
    발생 시각(event_ts)이 있는 행만 수신 지연(received − event)을 센다. 창 앞 요약 행은 발생 시각이 None이다."""

    hop_id: str
    hop_kind: str
    rows: list[tuple] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.rows.sort(key=lambda r: (r[0], r[1]))
        self._ing = [r[0] for r in self.rows]
        self._max_recv: list[datetime] = []
        self._max_exp: list[float] = []
        self._lat_pos: list[int] = []  # 발생 시각이 있는 행의 위치
        self._lat: list[float] = []  # 그 행의 수신 지연(초)
        mr, me = None, None
        for k, r in enumerate(self.rows):
            rv, ex = r[1], r[2]
            mr = rv if mr is None or rv > mr else mr
            me = ex if me is None or ex > me else me
            self._max_recv.append(mr)
            self._max_exp.append(me)
            if len(r) > 3 and r[3] is not None:
                self._lat_pos.append(k)
                self._lat.append((rv - r[3]).total_seconds())
        self._lat_n: int | None = None

    def at(self, t: datetime) -> tuple[datetime | None, float | None]:
        """주기 t까지 적재된 행의 (최대 수신 시각, 최대 기대 주기). 없으면 (None, None)."""
        i = bisect_right(self._ing, t)
        return (self._max_recv[i - 1], self._max_exp[i - 1]) if i else (None, None)

    def _prep_latency(self, n: int) -> None:
        """k번째 지연 행까지의 '최근 n건 중앙값'과 그 앞까지의 최소값(기준 지연)을 미리 센다."""
        meds, base, lo = [], [], None
        for k in range(len(self._lat)):
            m = statistics.median(self._lat[max(0, k - n + 1): k + 1])
            lo = m if lo is None or m < lo else lo
            meds.append(m)
            base.append(lo)
        self._med, self._base, self._lat_n = meds, base, n

    def latency_at(self, t: datetime, n: int) -> tuple[float | None, float | None, float | None]:
        """주기 t까지 적재된 행 중 최근 n건 수신 지연의 (중앙값, 기준 지연, 가장 최근 1건). 셀 행이 없으면 모두 None."""
        if self._lat_n != n:
            self._prep_latency(n)
        j = bisect_right(self._lat_pos, bisect_right(self._ing, t) - 1)
        return (self._med[j - 1], self._base[j - 1], self._lat[j - 1]) if j else (None, None, None)


@dataclass
class PathInput:
    equipment_id: str
    hops: list[HopSeries]  # 수집기까지(설비·통신·수집기). 순서는 KIND_ORDER로 정한다
    stage_ingests: list[datetime]  # 그 설비 trace의 적재 시각(Bronze 단계 heartbeat)
    anchor: datetime  # 그 실행의 첫 적재 시각 = 적재 Job 주기 격자의 기준


@dataclass
class HopView:
    hop_id: str
    hop_kind: str
    label: str
    owner: str
    state: str
    last_seen: datetime | None
    expected_s: float | None
    gap_s: float | None
    latency_s: float | None = None  # 최근 N건 수신 지연 중앙값(초, 기준 지연을 빼기 전 — 계약 latency_s)
    by_latency: bool = False  # 지금 지연이 '늦게 도착' 규칙에서 온 것(조용한 것이 아님)
    bad_since: datetime | None = None  # 표시 상태가 ok에서 벗어난 판정 주기(창 안에서만 셈)


@dataclass
class PathResult:
    equipment_id: str
    as_of: datetime
    hops: list[HopView]
    diagnosis: Diagnosis
    owner: str | None
    steps: int  # 이번 판정에서 다시 돈 주기 수


def build_spec(inp: PathInput, stage_hop: str | None) -> tuple[PathSpec, dict[str, str]]:
    hops = sorted(inp.hops, key=lambda h: KIND_ORDER.get(h.hop_kind, 9))
    kinds = {h.hop_id: h.hop_kind for h in hops}
    collector = next((h.hop_id for h in hops if h.hop_kind == "collector"), hops[-1].hop_id)
    path = [h.hop_id for h in hops]
    if stage_hop:
        path.append(stage_hop)
        kinds[stage_hop] = "stage"
    labels = {h: LABELS.get(k, h) for h, k in kinds.items()}
    return PathSpec(inp.equipment_id, path, collector, labels), kinds


class PathTracker:
    """설비 하나의 주기별 판정 상태(되튐 방지·보정 ② 이력). replay.run 설비 루프의 상태 변수들."""

    def __init__(self, spec: PathSpec, rules: Rules, latency_x: float = 1.0):
        self.spec, self.rules, self.latency_x = spec, rules, latency_x
        self.hop_state: dict[str, HopState] = {}
        self.prev_raw: dict[str, str] = {}
        self.resumed: dict[str, datetime] = {}
        self.by_latency: dict[str, bool] = {}  # 마지막 이상 순간 상태가 '늦게 도착' 규칙에서 왔나
        self.bad_since: dict[str, datetime] = {}

    def step(self, t: datetime, last: dict, exp: dict, lat: dict | None = None,
             lat_last: dict | None = None) -> tuple[dict[str, str], dict, Diagnosis]:
        """lat = 구간 → 기준 지연을 뺀 최근 N건 중앙값(초), lat_last = 기준 지연을 뺀 가장 최근 1건(모르면 없음)."""
        spec, rules = self.spec, self.rules
        lat, lat_last = lat or {}, lat_last or {}
        ci = spec.path.index(spec.collector_id)
        # 보정 ②: 수집기까지 구간은 "관측점 쪽 구간이 다시 살아난 시각"보다 앞선 침묵을 세지 않는다
        eff = dict(last)
        for k, hop in enumerate(spec.path[:ci]):
            resumes = [self.resumed[y] for y in spec.path[k + 1 : ci + 1] if y in self.resumed]
            if eff[hop] and resumes:
                eff[hop] = max(eff[hop], max(resumes))
        states: dict[str, str] = {}
        for hop in spec.path:
            gap = (t - eff[hop]).total_seconds() if eff[hop] else None
            raw = raw_state(gap, exp[hop], rules) if exp[hop] else UNKNOWN
            # 늦게 도착: ok → delayed로만 올린다(끊김으로 올리거나 끊김을 낮추지 않음).
            # 들어갈 때는 최근 N건 중앙값, 이미 지연이면 가장 최근 1건도 늦으면 유지 — 지연이 시작될 때 첫 늦은 레코드가 오기 전
            # 침묵(경과 규칙 지연)에서 중앙값이 따라잡을 때까지(⌈N/2⌉건) 정상으로 깜박이지 않게.
            lim = exp[hop] * self.latency_x if exp[hop] and self.latency_x > 0 else None
            late = raw == OK and lim is not None and (
                (lat.get(hop) is not None and lat[hop] > lim)
                or (self.hop_state.get(hop, HopState()).state == DELAYED
                    and lat_last.get(hop) is not None and lat_last[hop] > lim))
            if late:
                raw = DELAYED
            if raw in (DELAYED, DOWN):
                self.by_latency[hop] = late
            if self.prev_raw.get(hop) in (DELAYED, DOWN) and raw == OK and not self.by_latency.get(hop):
                self.resumed[hop] = last[hop]  # 다시 소식이 온 시각
                if hop in spec.path[: ci + 1]:
                    # 앞 구간과 수집기 뒤 단계의 그동안 침묵은 이 구간 탓이었다 — 되튐 방지 이력을 지워 바로 다시 판정한다
                    for h in spec.path[: spec.path.index(hop)] + spec.path[ci + 1 :]:
                        self.hop_state[h] = HopState()
            self.prev_raw[hop] = raw
            states[hop] = self.hop_state.setdefault(hop, HopState()).update(raw, rules)
        for hop, st in states.items():
            if st not in (DELAYED, DOWN):
                self.bad_since.pop(hop, None)
            else:
                self.bad_since.setdefault(hop, t)
        # 원인 후보(수집기 쪽에서 첫 이상 구간)가 '늦게 도착'으로만 지연이면 보정 ①을 건너뛴다(조용한 구간이 아니다)
        hit = next((h for h in reversed(spec.path[: ci + 1]) if states[h] in (DELAYED, DOWN)), None)
        if hit is not None and self.is_late(hit, states):
            return states, eff, diagnose(spec, states, rules=rules)
        return states, eff, diagnose(spec, states, eff, exp, t, rules)

    def is_late(self, hop: str, states: dict[str, str]) -> bool:
        return states.get(hop) == DELAYED and bool(self.by_latency.get(hop))


def observe(inp: PathInput, spec: PathSpec, kinds: dict[str, str], t: datetime, step_s: float,
            latency_n: int = 5, baseline: bool = True) -> tuple[dict, dict, dict, dict, dict]:
    """주기 t의 (마지막 수신, 기대 주기, 최근 수신 지연 중앙값, 기준 지연을 뺀 중앙값, 기준 지연을 뺀 가장 최근 1건)."""
    series = {h.hop_id: h for h in inp.hops}
    last, exp, med, lat, lat_last = {}, {}, {}, {}, {}
    for hop in spec.path:
        if kinds[hop] == "stage":
            i = bisect_right(inp.stage_ingests, t)
            last[hop], exp[hop] = (inp.stage_ingests[i - 1] if i else None), step_s
        else:
            last[hop], exp[hop] = series[hop].at(t)
            m, b, x = series[hop].latency_at(t, latency_n)
            if m is not None:
                b = b if baseline else 0.0
                med[hop], lat[hop], lat_last[hop] = m, m - b, x - b
    return last, exp, med, lat, lat_last


def grid(anchor: datetime, as_of: datetime, step_s: float, window_s: float) -> list[datetime]:
    """판정할 주기 시각들(anchor + k·step ≤ as_of, 창 안). 판정 시각이 격자 위가 아니면 끝에 판정 시각을 더한다."""
    if as_of < anchor:
        return [as_of]
    k0 = max(0, math.ceil(((as_of - anchor).total_seconds() - window_s) / step_s))
    k1 = math.floor((as_of - anchor).total_seconds() / step_s + 1e-9)
    ts = [anchor + timedelta(seconds=step_s * k) for k in range(k0, k1 + 1)]
    if not ts or ts[-1] != as_of:
        ts.append(as_of)
    return ts


def judge_path(inp: PathInput, as_of: datetime, rules: Rules, step_s: float, window_s: float,
               stage_hop: str | None, latency_n: int = 5, latency_x: float = 1.0,
               latency_baseline: bool = True) -> PathResult:
    spec, kinds = build_spec(inp, stage_hop)
    n = max(1, latency_n)
    tr = PathTracker(spec, rules, latency_x)
    ts = grid(inp.anchor, as_of, step_s, window_s)
    states, last, exp, med, d = {}, {}, {}, {}, None
    for t in ts:
        last, exp, med, lat, lat_last = observe(inp, spec, kinds, t, step_s, n, latency_baseline)
        states, _, d = tr.step(t, last, exp, lat, lat_last)
    hops = []
    for hop in spec.path:
        ls = last.get(hop)
        st = states.get(hop, UNKNOWN)
        hops.append(HopView(hop, kinds[hop], LABELS.get(kinds[hop], hop), OWNERS.get(kinds[hop], ""),
                            st, ls, exp.get(hop),
                            round((as_of - ls).total_seconds(), 3) if ls else None,
                            round(med[hop], 3) if hop in med else None,
                            tr.is_late(hop, states), tr.bad_since.get(hop)))
    owner = OWNERS.get(kinds.get(d.hop_id, ""), None) if d.hop_id else None
    return PathResult(inp.equipment_id, as_of, hops, d, owner, len(ts))


def worst_state(hops: list[HopView]) -> str:
    return max((h.state for h in hops), key=lambda s: SEVERITY.get(s, 0), default=UNKNOWN)
