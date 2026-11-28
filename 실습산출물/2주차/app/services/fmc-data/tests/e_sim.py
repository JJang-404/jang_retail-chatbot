"""시제품 E 판정 모델 시험용 시뮬레이션(화면 없음) — value_model을 그대로 쓴다.

출처(J-6 복사 후 수정): 산출물/최종/FMC/시제품_E_모니터링/점검/sim.mjs (rng·makeTool·trial·requal·genValuesWith)
난수(LCG)와 Box–Muller 호출 순서를 그대로 옮겨, 같은 시드면 JS와 같은 난수열이 나온다.
"""

from __future__ import annotations

import math

from fmc_data.value_model import (
    CLEAN_EVERY, FAULTS, RECOVER, Judge, classify, gen_values, judge_wafer, learn_baseline, make_true_base,
    recovery_score, z_scores,
)


class Rng:
    def __init__(self, seed0: int):
        self.seed = seed0 & 0xFFFFFFFF

    def rand(self) -> float:
        self.seed = (self.seed * 1664525 + 1013904223) & 0xFFFFFFFF
        return self.seed / 2**32

    def gauss(self) -> float:
        u = self.rand() or 1e-9
        a = math.sqrt(-2 * math.log(u))  # JS: 왼쪽 인자(log)를 먼저 평가
        return a * math.cos(2 * math.pi * self.rand())


LEARN = 100


class Tool:
    def __init__(self, true_base, base, since):
        self.true_base, self.base, self.since, self.J = true_base, base, since, Judge()


def make_tool(i: int, g: Rng) -> Tool:
    true_base = make_true_base(i, g.gauss)
    since = math.floor(g.rand() * CLEAN_EVERY)
    rows = []
    for _ in range(LEARN):
        rows.append({"since": since, "values": gen_values(since, None, g.gauss, true_base)})
        since = (since + 1) % CLEAN_EVERY
    return Tool(true_base, learn_baseline(rows), since)


def trial(type_: str | None, g: Rng, start: int = 30, wafers: int = 90, n: int = 3, tool: int = 0,
          faults: dict = FAULTS) -> dict:
    T = make_tool(tool, g)
    fault, false_alarm = None, 0
    for w in range(wafers):
        if type_ and w == start:
            fault = {"type": type_, "n": 0, "scale": 1}
        v = gen_values(T.since, fault, g.gauss, T.true_base, faults)
        _, _, alarm = judge_wafer(T.J, v, T.since, n, T.base)
        T.since = (T.since + 1) % CLEAN_EVERY
        if T.since == 0:
            T.J.reset()
        if alarm:
            if not fault:
                false_alarm += 1
                T.J.reset()
                continue
            return {"hit": True, "delay": fault["n"] + 1, "cls": classify(alarm), "false_alarm": false_alarm,
                    "T": T, "fault": fault, "alarm": alarm}
        if fault:
            fault["n"] += 1
    return {"hit": False, "false_alarm": false_alarm}


def requal(T: Tool, fault: dict | None, g: Rng) -> dict:
    passed = 0
    for d in range(1, RECOVER["max"] + 1):
        if fault and FAULTS[fault["type"]]["cls"] == "chamber":
            fault["scale"] *= 0.45
        v = gen_values(T.since, fault, g.gauss, T.true_base)
        if fault:
            fault["n"] += 1
        sc = recovery_score(z_scores(v, T.since, T.base))
        passed = passed + 1 if d > RECOVER["min"] and sc["ok"] else 0 if d > RECOVER["min"] else passed
        if passed >= RECOVER["need"]:
            return {"ok": True, "dummies": d}
    return {"ok": False, "dummies": RECOVER["max"]}
