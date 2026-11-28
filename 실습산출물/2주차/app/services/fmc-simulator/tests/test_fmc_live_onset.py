"""fmc-live 값 이상의 진행 속도(W1-P3-06 R) — DB 없음.

요구 FMC-F008-AC5(개정): 드리프트 3종(A06·A07·A08)은 대표 센서가 **웨이퍼마다 1σ 이하**씩 누적으로 벗어나고,
현장 판정 규칙이 주입 뒤 **10매 이내**(첫 매는 아님)에 알람을 낸다. A05(Wafer Sliding)만 단발 — 첫 영향 웨이퍼 1매.

판정 규칙은 fmc-data 쪽(fmc_data/value_model.py)을 **읽기 전용으로 import**해 그대로 돌린다(5σ 단발·같은 계통 4σ 2개·EWMA,
연속 N매 규칙은 서비스 기본값 FMC_RUN_RULE_N = 0 → 끔). 기준선·계통별 Judge·세정 초기화는 fmc_data/value_judge.py와 같은 방식이다.
이렇게 '진짜 규칙'으로 재어야 속도 조정이 맞는지 알 수 있다(값만 보고 짐작하지 않는다).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

import pytest

from fmc_simulator.contract import ts_to_ms
from fmc_simulator.live_engine import VALUE_FAULTS, LiveEngine, load_config

T0 = 1_800_000_000_000
P = 15_000
SIG = {"A05": (1001, -1), "A06": (9701, -1), "A07": (2001, +1), "A08": (1004, +1)}  # 대표 센서·방향
CLS = {"A05": "event_wafer", "A06": "sensor_oes", "A07": "part_mfc", "A08": "temp_ctrl"}  # value_model 분류
DRIFT = ["A06", "A07", "A08"]
BASELINE_N = 25  # fmc-data 판정 루프 기본값 FMC_LOOP_BASELINE_WAFERS
AFTER = 12       # 주입 뒤 볼 웨이퍼 수(10매 이내 기준보다 넉넉히)
EQS = ["EQP-01", "EQP-04", "EQP-08"]  # EQP-08은 창 안에서 세정이 일어난다(판정 초기화까지 함께 본다)

VM_PATH = Path(__file__).resolve().parents[2] / "fmc-data" / "fmc_data" / "value_model.py"


@pytest.fixture(scope="module")
def vm():
    if not VM_PATH.exists():
        pytest.skip(f"fmc-data value_model 없음: {VM_PATH}")
    spec = importlib.util.spec_from_file_location("fmc_data_value_model_ro", VM_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclass가 모듈을 찾을 수 있게
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def offset_ms(cfg, eq):
    i = [e["id"] for e in cfg["equipment"]].index(eq)
    return i * P // len(cfg["equipment"])


def _skew(cfg, eq):
    return int(next(x for x in cfg["equipment"] if x["id"] == eq)["clock_skew_ms"])


def run_inject(cfg, eq, kind, phase_ms, wafers_before=3, wafers_after=4):
    """그 장비 웨이퍼 시작 + phase_ms 시각에 주입. (레코드, 엔진, 주입 시각)."""
    e = LiveEngine(cfg, start_ms=T0)
    at = T0 + offset_ms(cfg, eq) + wafers_before * P + phase_ms
    out = e.advance(at)
    e.inject(eq, kind, at)
    for k in range(1, wafers_after + 2):
        out += e.advance(at + k * P)
    return out, e, at


def dep_by_wafer(rows, eq):
    """웨이퍼별 DEP 표본 {wafer_id: {svid: [(event_ms, value)]}}, 웨이퍼 순서, 세정 후 매수."""
    g: dict[str, dict[int, list]] = defaultdict(lambda: defaultdict(list))
    order, since = [], {}
    for r in rows:
        if r["record_type"] == "trace" and r["equipment_id"] == eq and r["step_id"] == "DEP":
            if r["wafer_id"] not in g:
                order.append(r["wafer_id"])
            g[r["wafer_id"]][r["svid"]].append((ts_to_ms(r["event_ts"]), r["value"]))
            since[r["wafer_id"]] = r["wafers_since_clean"]
    return g, order, since


def wafer_values(g, order):
    """센서마다 DEP 표본이 다 모인 웨이퍼의 센서별 평균(fmc-data value_judge.summarize와 같은 웨이퍼 값).
    마지막 웨이퍼는 잘릴 수 있어 표본 수가 최대인 웨이퍼만 남긴다."""
    svids = {sv for w in order for sv in g[w]}
    most = {sv: max(len(g[w].get(sv, [])) for w in order) for sv in svids}
    out = []
    for w in order:
        if all(len(g[w].get(sv, [])) == n for sv, n in most.items()):
            out.append((w, {sv: sum(v for _, v in pts) / len(pts) for sv, pts in g[w].items()}))
    return out


def first_alarm_wafer(vm, series, since, first_wafer_id):
    """fmc-data와 같은 판정: 처음 BASELINE_N매로 기준선 → 계통마다 Judge. 돌려주는 값 = 첫 알람이 주입 뒤 몇 매째인가
    (첫 영향 웨이퍼 = 1), 알람이 없으면 None. 주입 전 알람은 0 이하 값이 되어 테스트가 잡는다."""
    base = vm.learn_baseline([{"since": since[w], "values": v} for w, v in series[:BASELINE_N]])
    judges = {g: vm.Judge(excluded={s.svid for s in vm.SENSORS if vm.GROUP_OF[s.svid] != g}) for g in vm.GROUPS}
    first = [w for w, _ in series].index(first_wafer_id)
    prev = None
    for i, (w, values) in enumerate(series[BASELINE_N:], start=BASELINE_N):
        if prev is not None and since[w] < prev:  # 세정 — 모든 계통 초기화(value_judge.judge_wafers)
            for J in judges.values():
                J.reset()
        prev = since[w]
        hit = None
        for g, J in judges.items():
            _, _, a = vm.judge_wafer(J, values, since[w], None, base)
            if a is not None:
                J.reset()
                hit = hit or a
        if hit is not None:
            return i - first + 1, hit
    return None, None


@pytest.fixture(scope="module")
def runs(cfg):
    """(종류, 장비) → (레코드, 엔진). 한 번만 돌린다(웨이퍼 37매 × 8대)."""
    return {(k, eq): run_inject(cfg, eq, k, 500, wafers_before=BASELINE_N, wafers_after=AFTER)[:2]
            for k in SIG for eq in EQS}


# ---------------------------------------------------------------- 서서히 벗어난다(§R)
def wafer_dev_sigma(cfg, eq, svid, rows, normal_rows, first_wafer_id):
    """첫 영향 웨이퍼부터 웨이퍼별 '이상 때문에 벗어난 양'[σ] — 같은 시드의 정상 실행과의 DEP 평균 차.
    정상 부분 값은 이상을 넣어도 같으므로(난수 분리) 잡음이 지워진 순수 이상 편차가 나온다."""
    sd = float(next(x for x in cfg["sensors"] if x["svid"] == svid)["sd"])
    a, order, _ = dep_by_wafer(rows, eq)
    b, _, _ = dep_by_wafer(normal_rows, eq)
    out = []
    for w in order[order.index(first_wafer_id):]:
        if w in b and len(a[w][svid]) == len(b[w][svid]) == max(len(b[x][svid]) for x in b):
            out.append((sum(v for _, v in a[w][svid]) / len(a[w][svid])
                        - sum(v for _, v in b[w][svid]) / len(b[w][svid])) / sd)
    return out


@pytest.fixture(scope="module")
def normal_rows(cfg, runs):
    end = max(ts_to_ms(r["received_ts"]) for rows, _ in runs.values() for r in rows)
    return LiveEngine(cfg, start_ms=T0).advance(end)


@pytest.mark.parametrize("kind", DRIFT)
def test_drift_designed_rate_is_at_most_one_sigma_per_wafer(cfg, kind):
    """§R 설계값: 잡음 없는 기준 신호에 이상 식만 걸면 대표 센서가 매마다 1σ 이하씩 누적으로 벗어난다."""
    svid, sign = SIG[kind]
    s = next(x for x in cfg["sensors"] if x["svid"] == svid)
    mean, sd = float(s["mean"]), float(s["sd"])
    f = VALUE_FAULTS[kind]
    dev = [sign * (f.apply(n, svid, mean, 1.0) - mean) / sd for n in range(12)]
    assert 0 < dev[0] <= 1.0 + 1e-9, dev[:3]  # 첫 매 = 작은 계단(1σ 이하)
    assert all(0 < b - a <= 1.0 + 1e-9 for a, b in zip(dev, dev[1:])), dev


# 곱셈형 이상(A06 OES·A07 MFC)은 벗어나는 양이 그 웨이퍼 신호 크기에 비례한다 → 웨이퍼 잡음(±3σ)만큼 설계값에서 흔들린다.
# A06은 σ가 평균의 1 %(0.8/80)라 최대 3 %, A07은 0.375 %라 1.2 %. 덧셈형(A08)은 0 %.
RATE_TOL = 1.03


@pytest.mark.parametrize("kind", DRIFT)
@pytest.mark.parametrize("eq", EQS)
def test_drift_deviates_at_most_one_sigma_per_wafer(cfg, runs, normal_rows, kind, eq):
    """§R 실측: 실제 생성한 웨이퍼에서도 누적 편차가 '매수 × 1σ' 안에 있고, 계속 같은 방향으로만 커진다."""
    rows, e = runs[(kind, eq)]
    svid, sign = SIG[kind]
    dev = [sign * d for d in wafer_dev_sigma(cfg, eq, svid, rows, normal_rows, e.injections[0].first_wafer_id)]
    assert len(dev) >= 10
    assert all(0 < d <= (n + 1) * RATE_TOL for n, d in enumerate(dev)), dev
    assert all(b > a for a, b in zip(dev, dev[1:])), dev  # 한 번 벗어나기 시작하면 되돌아오지 않는다


def test_a05_is_a_single_wafer_event(cfg, runs, normal_rows):
    """A05는 그 웨이퍼 한 장의 사건(§R) — 단발 그대로. 첫 매만 크게 벗어나고 다음 매부터 정상."""
    rows, e = runs[("A05", "EQP-01")]
    dev = wafer_dev_sigma(cfg, "EQP-01", 1001, rows, normal_rows, e.injections[0].first_wafer_id)
    assert dev[0] < -5.0 and all(abs(x) < 1e-9 for x in dev[1:])


# ---------------------------------------------------------------- 진짜 규칙으로 잰 알람 시점(§R, FMC-F008-AC5)
@pytest.mark.parametrize("kind", DRIFT)
@pytest.mark.parametrize("eq", EQS)
def test_drift_alarm_within_10_wafers_and_not_first(cfg, vm, runs, kind, eq):
    rows, e = runs[(kind, eq)]
    g, order, since = dep_by_wafer(rows, eq)
    n, alarm = first_alarm_wafer(vm, wafer_values(g, order), since, e.injections[0].first_wafer_id)
    assert n is not None and 2 <= n <= 10, (n, alarm)
    assert alarm.contract_rule in ("sigma5_single", "sigma4_double", "ewma"), alarm
    assert set(alarm.svids) <= set(VALUE_FAULTS[kind].svids), alarm  # 그 이상이 건드린 센서만 잡힌다


@pytest.mark.parametrize("eq", EQS)
def test_a05_alarms_on_the_first_wafer(cfg, vm, runs, eq):
    rows, e = runs[("A05", eq)]
    g, order, since = dep_by_wafer(rows, eq)
    n, alarm = first_alarm_wafer(vm, wafer_values(g, order), since, e.injections[0].first_wafer_id)
    assert n == 1 and alarm.contract_rule == "sigma5_single", (n, alarm)


@pytest.mark.parametrize("kind", list(SIG))
def test_alarm_is_classified_as_the_injected_cause(cfg, vm, runs, kind):
    """알람이 났을 때 원인 분류가 주입한 종류와 맞는다(FMC-F002-AC3)."""
    rows, e = runs[(kind, "EQP-01")]
    g, order, since = dep_by_wafer(rows, "EQP-01")
    _, alarm = first_alarm_wafer(vm, wafer_values(g, order), since, e.injections[0].first_wafer_id)
    assert vm.classify(alarm) == CLS[kind], vm.classify_detail(alarm)["ranking"][:3]


# ---------------------------------------------------------------- 첫 영향 웨이퍼 고르기(그대로)
@pytest.mark.parametrize("kind", list(SIG))
def test_in_progress_wafer_before_dep_is_affected(cfg, kind):
    eq = "EQP-03"
    e0 = LiveEngine(cfg, start_ms=T0)
    normal = []
    for k in range(1, 9):
        normal += e0.advance(T0 + k * P)
    rows, e, at = run_inject(cfg, eq, kind, 500)  # 웨이퍼 시작 0.5초 뒤 = STABILIZE 중
    inj = e.injections[0]
    cur_t0 = T0 + offset_ms(cfg, eq) + 3 * P
    cur = next(r["wafer_id"] for r in rows if r["record_type"] == "trace" and r["equipment_id"] == eq
               and ts_to_ms(r["event_ts"]) - _skew(cfg, eq) == cur_t0)
    assert inj.first_wafer_id == cur  # 진행 중 웨이퍼부터
    nb = {(r["equipment_id"], r["svid"], r["event_ts"]): r["value"] for r in normal if r["record_type"] == "trace"}
    for r in rows:
        if r["record_type"] != "trace" or r["wafer_id"] != cur:
            continue
        t = ts_to_ms(r["event_ts"]) - _skew(cfg, eq)
        if t < at:  # 주입 전 표본(이미 나간 것 포함)은 그대로
            assert r["value"] == nb[(eq, r["svid"], r["event_ts"])]
    svid, _ = SIG[kind]
    dep_changed = [r for r in rows if r["record_type"] == "trace" and r["wafer_id"] == cur and r["step_id"] == "DEP"
                   and r["svid"] == svid and r["value"] != nb[(eq, svid, r["event_ts"])]]
    assert dep_changed


def test_after_dep_start_next_wafer_is_first(cfg):
    eq = "EQP-06"
    rows, e, at = run_inject(cfg, eq, "A06", 2_500)  # 이미 DEP 중 → 다음 웨이퍼부터
    _, order, _ = dep_by_wafer(rows, eq)
    cur_t0 = T0 + offset_ms(cfg, eq) + 3 * P
    cur = next(r["wafer_id"] for r in rows if r["record_type"] == "trace" and r["equipment_id"] == eq
               and ts_to_ms(r["event_ts"]) - _skew(cfg, eq) == cur_t0)
    assert e.injections[0].first_wafer_id == order[order.index(cur) + 1]


def test_first_wafer_dep_starts_within_one_period(cfg, runs):
    """첫 영향 웨이퍼의 DEP는 주입 뒤 한 주기(15초) 안에 시작한다 — 화면에 곧 '벗어나기 시작'이 보인다."""
    for (kind, eq), (rows, e) in runs.items():
        at = e.injections[0].since_ms
        g, _, _ = dep_by_wafer(rows, eq)
        t_dep = min(t for pts in g[e.injections[0].first_wafer_id].values() for t, _ in pts)
        assert at <= t_dep - _skew(cfg, eq) < at + P, (kind, eq)


# ---------------------------------------------------------------- 모양·속도 설정
def wafer_means_diff(cfg, eq, kind, svid, scale_cfg=None):
    """주입 실행 − 정상 실행의 웨이퍼별 DEP 평균 차(첫 영향 웨이퍼부터)."""
    c = scale_cfg or cfg
    rows, e, _ = run_inject(c, eq, kind, 500, wafers_after=8)
    end = max(ts_to_ms(r["received_ts"]) for r in rows)
    normal = LiveEngine(c, start_ms=T0).advance(end)
    a, order, _ = dep_by_wafer(rows, eq)
    b, _, _ = dep_by_wafer(normal, eq)
    out = []
    for w in order[order.index(e.injections[0].first_wafer_id):]:
        if w in b and len(a[w][svid]) == len(b[w][svid]):
            out.append(sum(v for _, v in a[w][svid]) / len(a[w][svid]) - sum(v for _, v in b[w][svid]) / len(b[w][svid]))
    return out


def test_shapes_after_first_wafer(cfg):
    """모양은 그대로: A06 계속 감소, A07 계단 뒤 증가, A08 HTR_PV↑·HTR_OUT↓ 드리프트."""
    a06 = wafer_means_diff(cfg, "EQP-02", "A06", 9701)
    assert len(a06) >= 6 and all(y < x for x, y in zip(a06, a06[1:]))
    a07 = wafer_means_diff(cfg, "EQP-02", "A07", 2001)
    assert all(y > x for x, y in zip(a07, a07[1:]))
    a08t = wafer_means_diff(cfg, "EQP-02", "A08", 1004)
    a08o = wafer_means_diff(cfg, "EQP-02", "A08", 1010)
    assert all(y > x > 0 for x, y in zip(a08t, a08t[1:])) and all(y < x < 0 for x, y in zip(a08o, a08o[1:]))


def test_sensor_ratio_within_a08_kept(cfg):
    """한 이상 안의 센서 비율은 그대로(A08 HTR_PV : HTR_OUT = +0.12 ℃ : −0.3 %)."""
    t = wafer_means_diff(cfg, "EQP-02", "A08", 1004)
    o = wafer_means_diff(cfg, "EQP-02", "A08", 1010)
    assert all(abs(x - 0.12 * (i + 1)) < 1e-3 and abs(y + 0.3 * (i + 1)) < 1e-3 for i, (x, y) in enumerate(zip(t, o)))


def test_chamber_stays_slow(cfg):
    """chamber(막 누적 가속)는 시제품 E 그대로 Vrms +0.5 V(1.25σ)/매."""
    d = wafer_means_diff(cfg, "EQP-04", "chamber", 1001)
    assert abs(d[0] - 0.5) < 1e-3 and abs(d[1] - 1.0) < 1e-3


def test_drift_rate_scale_speeds_up(cfg):
    """drift_rate_scale: 2 = 두 배 빨리(빠른 시연). 모양·비율은 그대로."""
    c = copy.deepcopy(cfg)
    c["drift_rate_scale"] = 2.0
    one = wafer_means_diff(cfg, "EQP-01", "A08", 1004)
    two = wafer_means_diff(c, "EQP-01", "A08", 1004, scale_cfg=c)
    assert all(abs(b - 2 * a) < 1e-3 for a, b in zip(one, two))


def test_drift_rate_scale_must_be_positive(cfg):
    for bad in (0, -1):
        c = copy.deepcopy(cfg)
        c["drift_rate_scale"] = bad
        with pytest.raises(ValueError, match="drift_rate_scale"):
            LiveEngine(c)


def test_normal_output_independent_of_setting(cfg):
    """주입이 없으면 설정값과 상관없이 정상 출력이 같다(source.ref의 config 해시만 다름)."""
    c = copy.deepcopy(cfg)
    c["drift_rate_scale"] = 3.0
    strip = lambda rows: [{k: v for k, v in r.items() if k != "source"} for r in rows]  # noqa: E731
    a = LiveEngine(cfg, start_ms=T0).advance(T0 + 20 * P)
    b = LiveEngine(c, start_ms=T0).advance(T0 + 20 * P)
    assert json.dumps(strip(a)) == json.dumps(strip(b))


def test_state_reports_scale_and_first_wafer(cfg):
    e = LiveEngine(cfg, start_ms=T0)
    e.advance(T0 + 3 * P + 500)
    e.inject("EQP-01", "A07", T0 + 3 * P + 500)
    s = e.state()
    assert s["drift_rate_scale"] == 1.0
    assert s["injected"][0]["first_wafer_id"] and s["injected"][0]["wafers_since_inject"] == 1
