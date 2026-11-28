"""시제품 E 판정 모델 시험을 pytest로 옮긴 것 — 같은 시드·같은 합격선으로 같은 결과가 나와야 한다.

출처(J-6 복사 후 수정): 산출물/최종/FMC/시제품_E_모니터링/점검/model.test.mjs (node --test, 24개)
수정: 표(report)는 마지막 시험에서 출력하고 FMC_E_REPORT 경로가 있으면 JSON으로도 쓴다(시제품 출력과 숫자 대조용).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fmc_data.value_model import (
    CLASSES, FAULTS, HB, SENSORS, SV, Alarm, classify, compensation, hop_state, judge_path, tttm,
)
from tests.e_sim import LEARN, Rng, make_tool, requal, trial

PASS = {"detect": 0.99, "classify": 0.95, "delay_median": 15, "false_per_400k": 20, "recover_chamber": 0.99}
TRIALS = 1000
REPORT: list[dict] = []
SIM_CFG = Path(__file__).resolve().parents[7] / "산출물" / "services" / "fmc-simulator" / "config" / "sample.yaml"


def median(a):
    return sorted(a)[len(a) // 2]


def test_데이터_센서_SVID_이름_기울기가_시뮬레이터_설정과_같다():
    if not SIM_CFG.exists():
        pytest.skip(f"시뮬레이터 설정 없음: {SIM_CFG}")
    import yaml

    cfg = {s["svid"]: s for s in yaml.safe_load(SIM_CFG.read_text(encoding="utf-8"))["sensors"]}
    for s in SENSORS:
        assert s.svid in cfg, f"시뮬레이터에 SVID {s.svid} 없음"
        assert cfg[s.svid]["name"] == s.name, f"SVID {s.svid} 이름"
        assert (cfg[s.svid].get("per_wafer_delta") or {}).get("DEP", 0) == s.slope, f"SVID {s.svid} 기울기"
    assert SV[9701].name == "SPOES_N367"


def test_기준선_정상_100매로_학습한_기준선이_실제의_4표준오차_안():
    g = Rng(11)
    tol = 4 / LEARN**0.5
    for i in range(8):
        T = make_tool(i, g)
        for s in SENSORS:
            assert abs(T.base[s.svid] - T.true_base[s.svid]) < tol * s.sd, f"EQP-0{i + 1} {s.name}"


def test_설비비교_EQP05_히터출력이_가장_크게_벗어나고_3시그마를_넘는다():
    g = Rng(12)
    bases = {f"EQP-0{i + 1}": make_tool(i, g).base for i in range(8)}
    t = tttm(bases)
    best = {"v": 0}
    for s in SENSORS:
        for i, z in t[s.svid].items():
            if abs(z) > abs(best["v"]):
                best = {"v": z, "id": i, "svid": s.svid}
    assert (best["id"], best["svid"]) == ("EQP-05", 1010) and best["v"] > 3


@pytest.mark.parametrize("type_", list(FAULTS))
def test_판정_이상8종_탐지99_분류95_지연중앙15매(type_):
    g = Rng(1000 + len(type_) * 97 + ord(type_[0]))
    hit = ok = 0
    d, wrong = [], {}
    for i in range(TRIALS):
        r = trial(type_, g, tool=i % 8)
        if not r["hit"]:
            continue
        hit += 1
        d.append(r["delay"])
        if r["cls"] == FAULTS[type_]["cls"]:
            ok += 1
        else:
            wrong[r["cls"]] = wrong.get(r["cls"], 0) + 1
    REPORT.append({"type": type_, "detect": hit / TRIALS, "cls": ok / hit if hit else 0, "delay": median(d),
                   "wrong": wrong})
    assert hit / TRIALS >= PASS["detect"], f"탐지율 {hit / TRIALS:.1%}"
    assert ok / hit >= PASS["classify"], f"분류 {ok / hit:.1%} 오분류 {wrong}"
    assert median(d) <= PASS["delay_median"], f"지연 중앙 {median(d)}매"


def test_판정_정상운전_40만매_오경보_20건_이하():
    g = Rng(77)
    fa = sum(trial(None, g, start=10**9, wafers=200, tool=i % 8)["false_alarm"] for i in range(2000))
    REPORT.append({"type": "normal", "false_alarms": fa})
    assert fa <= PASS["false_per_400k"], f"오경보 {fa}건"


def test_분류_권장조치_챔버만_재인증():
    want = {"chamber": "requal", "part_heater": "stop", "temp_ctrl": "stop", "part_mfc": "stop", "leak": "stop",
            "rf_match": "stop", "sensor_oes": "exclude", "event_wafer": "continue", "unknown": "stop"}
    for k, v in want.items():
        assert CLASSES[k]["recommend"] == v, k
    for f in FAULTS.values():
        assert f["cls"] in CLASSES, f["label"]


def test_분류_편차가_없거나_닮지_않으면_분류불가():
    zero = {s.svid: 0 for s in SENSORS}
    assert classify(Alarm("EWMA", [], "ewma", zero)) == "unknown"
    odd = {**zero, 1003: 3, 2002: 3, 1004: -3}
    assert classify(Alarm("EWMA", [], "ewma", odd)) == "unknown"



VARIANTS = {
    "chamber": {"label": "챔버 상태 변형(히터 출력 반, Tune 두 배)", "cls": "chamber",
                "apply": lambda f, s, v: v + {1001: 0.5, 1012: 0.15, 1013: -0.18, 1010: 0.25, 1011: 0.15}.get(s, 0) * (f["n"] + 1) * f["scale"]},
    "leak": {"label": "리크 변형(N 367 신호 없음)", "cls": "leak",
             "apply": lambda f, s, v: v + {1011: 0.6, 1003: 0.006}.get(s, 0) * f["scale"]},
    "mfc": {"label": "MFC 변형(SiH4 유량 하락)", "cls": "part_mfc",
            "apply": lambda f, s, v: v * (1 - 0.01 * (f["n"] + 1)) if s == 2002 else v},
    "rf_match": {"label": "매처 변형(Tune 하락)", "cls": "rf_match",
                 "apply": lambda f, s, v: v + 0.25 * (f["n"] + 1) if s == 1006 else v - 0.12 * (f["n"] + 1) if s == 1013 else v},
    "heater_aging": {"label": "히터 열화 변형(느리게 0.06 %/매)", "cls": "part_heater",
                     "apply": lambda f, s, v: v + 0.06 * (f["n"] + 1) if s == 1010 else v},
    "oes": {"label": "OES 창 오염 변형(느리게)", "cls": "sensor_oes",
            "apply": lambda f, s, v: v * max(0.55, 1 - 0.015 * (f["n"] + 1)) if s == 9701 else v},
}


@pytest.mark.parametrize("type_", list(VARIANTS))
def test_견고성_변형이상_탐지99_분류80(type_):
    V = VARIANTS[type_]
    g = Rng(5000 + ord(type_[0]) * 7)
    hit = ok = 0
    wrong = {}
    for i in range(500):
        r = trial(type_, g, tool=i % 8, faults={type_: V})
        if not r["hit"]:
            continue
        hit += 1
        if r["cls"] == V["cls"]:
            ok += 1
        else:
            wrong[r["cls"]] = wrong.get(r["cls"], 0) + 1
    REPORT.append({"variant": V["label"], "detect": hit / 500, "cls": ok / hit if hit else 0, "wrong": wrong})
    assert hit / 500 >= 0.99, f"탐지율 {hit / 500:.1%}"
    assert ok / hit >= 0.8, f"분류 {ok / hit:.1%} 오분류 {wrong}"


def test_재인증_챔버는_신호회복으로_99_통과_부품이상은_1퍼센트_이하():
    g = Rng(31)
    ok = n = 0
    used = []
    for i in range(500):
        r = trial("chamber", g, tool=i % 8)
        if not r["hit"]:
            continue
        n += 1
        q = requal(r["T"], r["fault"], g)
        if q["ok"]:
            ok += 1
            used.append(q["dummies"])
    REPORT.append({"type": "requal_chamber", "pass": ok / n, "dummies_median": median(used)})
    assert ok / n >= PASS["recover_chamber"], f"통과 {ok / n:.1%}"
    for t in ("heater_aging", "mfc"):
        p = n2 = 0
        for i in range(500):
            r = trial(t, g, tool=i % 8)
            if not r["hit"]:
                continue
            n2 += 1
            if requal(r["T"], r["fault"], g)["ok"]:
                p += 1
        REPORT.append({"type": f"requal_{t}", "pass": p / n2})
        assert p / n2 <= 0.01, f"{t} 통과 {p / n2:.1%}"


def test_보상제안_세정후_10매_두께29_파워_마이너스36_25():
    a = compensation(10)
    assert abs(a["thk"] - 29) < 1e-9 and abs(a["power"] + 36.25) < 1e-9
    assert abs(compensation(0, 0.33)["thk"] - 2.9) < 1e-9


def test_수집경로_주기2배_지연_5배_끊김_경계포함():
    i = HB["interval"]
    assert hop_state(2 * i) == "ok"
    assert hop_state(2 * i + 1) == "delayed"
    assert hop_state(5 * i) == "delayed"
    assert hop_state(5 * i + 1) == "down"


def test_수집경로_끊긴구간은_수집기에_가장_가까운_조용한_구간():
    i = HB["interval"]
    OK, DOWN, DELAY = i, 10 * i, 3 * i
    cases = [
        ({"EQP": OK, "LINK": OK, "COL": OK}, "ok", None),
        ({"EQP": DOWN, "LINK": OK, "COL": OK}, "down", "EQP"),
        ({"EQP": DOWN, "LINK": DOWN, "COL": OK}, "down", "LINK"),
        ({"EQP": DOWN, "LINK": DOWN, "COL": DOWN}, "down", "COL"),
        ({"EQP": DELAY, "LINK": DELAY, "COL": OK}, "delayed", "LINK"),
        ({"EQP": DELAY, "LINK": OK, "COL": OK}, "delayed", "EQP"),
    ]
    for ages, state, hop in cases:
        r = judge_path(ages)
        assert (r["state"], r["hop"]) == (state, hop), ages


@pytest.mark.parametrize("type_", list(FAULTS))
def test_API_설정_연속규칙_끔에서도_AC4_탐지99_분류95(type_):
    """서비스 기본값(FMC_RUN_RULE_N=0 — 정본 AC1·AC2 규칙만)에서도 FMC-F002-AC4를 지키는지. 시제품과 같은 시드."""
    g = Rng(1000 + len(type_) * 97 + ord(type_[0]))
    hit = ok = 0
    for i in range(TRIALS):
        r = trial(type_, g, tool=i % 8, n=None)
        if r["hit"]:
            hit += 1
            ok += r["cls"] == FAULTS[type_]["cls"]
    assert hit / TRIALS >= PASS["detect"] and ok / hit >= PASS["classify"], (hit, ok)


def test_API_설정_연속규칙_끔에서도_정상40만매_오경보_20건_이하():
    g = Rng(77)
    fa = sum(trial(None, g, start=10**9, wafers=200, tool=i % 8, n=None)["false_alarm"] for i in range(2000))
    assert fa <= PASS["false_per_400k"], fa


def test_zz_결과표_출력():
    """시제품 model_test_output.txt 와 같은 모양의 표. -s 로 보거나 FMC_E_REPORT 로 JSON 저장."""
    lines = ["| 경우 | 탐지율 | 분류 일치 | 지연 중앙(매) | 오분류 |", "|---|---|---|---|---|"]
    for r in REPORT:
        if "detect" in r and "variant" not in r:
            w = ", ".join(f"{k} {v}" for k, v in r["wrong"].items()) or "-"
            lines.append(f"| {FAULTS[r['type']]['label']} | {r['detect']:.1%} | {r['cls']:.1%} | {r['delay']} | {w} |")
    for r in REPORT:
        if r.get("type") == "normal":
            lines.append(f"| 정상 40만 매 | 오경보 {r['false_alarms']}건 | | | |")
        if r.get("type") == "requal_chamber":
            lines.append(f"| 챔버 상태 재인증(신호 회복) | 통과 {r['pass']:.1%} | 더미 중앙 {r['dummies_median']}매 | | |")
    for t in ("heater_aging", "mfc"):
        for r in REPORT:
            if r.get("type") == f"requal_{t}":
                lines.append(f"| {FAULTS[t]['label']}에 재인증(잘못된 조치) | 통과 {r['pass']:.1%} | | | |")
    for r in REPORT:
        if "variant" in r:
            w = ", ".join(f"{k} {v}" for k, v in r["wrong"].items()) or "-"
            lines.append(f"| [변형] {r['variant']} | {r['detect']:.1%} | {r['cls']:.1%} | | {w} |")
    print("\n" + "\n".join(lines))
    if os.environ.get("FMC_E_REPORT"):
        Path(os.environ["FMC_E_REPORT"]).write_text("\n".join(lines) + "\n", encoding="utf-8")
