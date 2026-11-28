"""값 판정 규칙 — 시제품 E ``model.js``를 Python으로 옮긴 것(규칙·통계, LLM 없음 — ADR-203).

출처(J-6 복사 후 수정): 산출물/최종/FMC/시제품_E_모니터링/viewer/model.js
  상수·함수 이름은 snake_case로 바꿨고, 계산 순서는 그대로 둔다(같은 난수열이면 같은 결과가 나오게 — tests/test_value_model_e.py).
  · JS ``reduce`` 합은 왼쪽부터 더한다. Python 3.12 ``sum()``은 float에 보정 합(Neumaier)을 써서 끝자리가 달라질 수 있다 → ``_lsum``.
  · JS 객체의 정수 키는 오름차순으로 돈다(recoveryScore의 ``Object.entries``) → ``sorted``.
수정: ① judge_wafer의 연속 N매 규칙은 ``run_n``이 None/0이면 끈다(정본 FMC-F002-AC1·AC2와 계약 rule 열거값에 없음).
        시제품 시험 재현 때는 run_n=3(시제품 ``trial`` 기본값)을 넘긴다.
      ② 판정 결과에 계약 rule 이름(sigma5_single·sigma4_double·ewma·run)을 함께 낸다(``contract_rule``).
      ③ 화면 전용(재인증 화면·3D)은 옮기지 않았다. 시뮬레이션 이상 주입(FAULTS)은 시험용으로 옮겼다.
근거·수치 표기([근거]/[가정값])는 원본 주석을 따른다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


def _lsum(xs) -> float:
    """JS reduce((a, v) => a + v, 0)와 같은 왼쪽부터의 단순 합."""
    a = 0.0
    for x in xs:
        a += x
    return a


# ---- 센서. 시뮬레이터 config/sample.yaml(2026-11-26 센서 구성)과 같은 SVID·이름 ----
# slope = 세정 후 1매당 정상 변화 [근거] 공정진단 개요 p.28·04차시 p.16. mv = 조작값(제어되는 값의 이상이 먼저 보이는 곳)
@dataclass(frozen=True)
class Sensor:
    svid: int
    name: str
    unit: str
    mean: float
    sd: float
    dp: int
    what: str
    slope: float = 0.0
    mv: bool = False


SENSORS: list[Sensor] = [
    Sensor(1004, "HTR_PV", "℃", 350.0, 0.15, 2, "히터 온도"),
    Sensor(1010, "HTR_OUT", "%", 40.0, 0.3, 1, "히터 출력", 0.4, True),
    Sensor(1001, "HF_VRMS", "V", 252.0, 0.4, 1, "RF 전압(V-I)", 0.33),
    Sensor(1012, "HF_LOAD", "%", 45.0, 0.2, 2, "매처 Load", 0.11, True),
    Sensor(1013, "HF_TUNE", "%", 55.0, 0.2, 2, "매처 Tune", -0.066, True),
    Sensor(1006, "RF_REF_POWER", "W", 5.0, 0.3, 1, "RF 반사파"),
    Sensor(1003, "CHAMBER_PRESSURE", "Torr", 2.7, 0.01, 3, "챔버 압력"),
    Sensor(1011, "APC_POS", "%", 30.0, 0.3, 1, "APC 개도", 0.11, True),
    Sensor(9701, "SPOES_N367", "count", 80.0, 0.8, 1, "OES N 367 nm"),
    Sensor(2001, "NH3_FLOW", "sccm", 80.0, 0.3, 1, "NH3 유량"),
    Sensor(2002, "SIH4_FLOW", "sccm", 50.0, 0.2, 1, "SiH4 유량"),
]
SV = {s.svid: s for s in SENSORS}
CLEAN_EVERY = 25  # 25매마다 세정

# 센서 계통(W1-P3-06 Q, 계약 0.3.0 SensorGroup). 값 이상은 계통마다 따로 판정·추적한다(시제품에 없는 서비스 추가).
GROUPS: dict[str, tuple[int, ...]] = {
    "rf": (1001, 1012, 1013, 1006),  # HF_VRMS·HF_LOAD·HF_TUNE·RF_REF_POWER
    "gas": (2001, 2002),  # NH3_FLOW·SIH4_FLOW
    "thermal": (1004, 1010),  # HTR_PV·HTR_OUT
    "vacuum": (1003, 1011),  # CHAMBER_PRESSURE·APC_POS
    "oes": (9701,),  # SPOES_N367
}
GROUP_OF = {sv: g for g, svs in GROUPS.items() for sv in svs}
GROUP_LABEL = {"rf": "RF", "gas": "가스", "thermal": "히터", "vacuum": "진공", "oes": "OES"}


def expected(s: Sensor, since: float, base: dict | None) -> float:
    """기대값 = 장비별 기준선 + 세정 후 매수 × 정상 기울기 (FMC-F002-AC1)."""
    b = base.get(s.svid) if base else None
    return (s.mean if b is None else b) + s.slope * since


def make_true_base(i: int, gauss) -> dict[int, float]:
    b = {}
    for s in SENSORS:
        b[s.svid] = s.mean + 0.7 * s.sd * gauss()
    if i == 4:
        b[1010] += 4.5 * SV[1010].sd  # EQP-05: 히터 출력이 다른 장비보다 높음(설비 비교 시연) [가정값]
    return b


def learn_baseline(rows: list[dict]) -> dict[int, float]:
    """정상 운전 행({since, values})에서 기준선 추정: 값 − 기울기 × 세정 후 매수의 평균."""
    b = {}
    for s in SENSORS:
        r = [x["values"][s.svid] - s.slope * x["since"] for x in rows]
        b[s.svid] = _lsum(r) / max(len(r), 1)
    return b


def tttm(bases: dict[str, dict[int, float]]) -> dict[int, dict[str, float]]:
    """설비 비교: 장비별 기준선이 전체 평균에서 장비 안 σ의 몇 배 떨어졌나 [근거] 10차시 p.36~37."""
    ids = list(bases)
    out = {}
    for s in SENSORS:
        v = [bases[i][s.svid] for i in ids]
        m = _lsum(v) / len(v)
        out[s.svid] = {i: (bases[i][s.svid] - m) / s.sd for i in ids}
    return out


# ---- 판정 규칙 (FMC-F002-AC1·AC2) ----
K = 3  # 연속 규칙의 이탈 기준(σ)
IMMEDIATE = 5  # 한 센서 5σ 이상이면 즉시
PAIR = 4  # 두 센서 이상이 같은 웨이퍼에서 4σ 이상이면 즉시
LAMBDA = 0.1  # EWMA 가중치
EWMA_L = 5  # EWMA 한계 = L·√(λ/(2−λ))


def ewma_limit() -> float:
    return EWMA_L * math.sqrt(LAMBDA / (2 - LAMBDA))


@dataclass
class Judge:
    run: dict[int, int] = field(default_factory=dict)
    ewma: dict[int, float] = field(default_factory=dict)
    hist: list[dict[int, float]] = field(default_factory=list)
    excluded: set[int] = field(default_factory=set)

    def reset(self) -> None:  # resetJudge — excluded는 남긴다
        self.run, self.ewma, self.hist = {}, {}, []


def z_scores(values: dict[int, float], since: float, base: dict | None) -> dict[int, float]:
    return {s.svid: (values[s.svid] - expected(s, since, base)) / s.sd for s in SENSORS}


@dataclass
class Alarm:
    rule: str  # 시제품 이름: 즉시 · 연속 N매 · EWMA
    svids: list[int]
    contract_rule: str  # 계약 이름: sigma5_single · sigma4_double · ewma · run
    vec: dict[int, float] = field(default_factory=dict)


def judge_wafer(J: Judge, values: dict[int, float], since: float, run_n: int | None, base: dict | None):
    """웨이퍼 1매 판정. 반환 (z, out, alarm|None). run_n이 None/0이면 연속 규칙을 쓰지 않는다."""
    z = z_scores(values, since, base)
    out = {}
    for s in SENSORS:
        out[s.svid] = abs(z[s.svid]) > K
        if s.svid in J.excluded:
            continue
        J.run[s.svid] = J.run.get(s.svid, 0) + 1 if out[s.svid] else 0
        J.ewma[s.svid] = (1 - LAMBDA) * J.ewma.get(s.svid, 0) + LAMBDA * z[s.svid]
    J.hist = (J.hist + [z])[-3:]
    live = [s for s in SENSORS if s.svid not in J.excluded]
    big = [s.svid for s in live if abs(z[s.svid]) >= IMMEDIATE]
    pair = [s.svid for s in live if abs(z[s.svid]) >= PAIR]
    lim = ewma_limit()
    alarm = None
    if big or len(pair) >= 2:
        alarm = Alarm("즉시", list(dict.fromkeys(big + pair)), "sigma5_single" if big else "sigma4_double")
    else:
        runs = [s.svid for s in live if run_n and J.run.get(s.svid, 0) >= run_n]
        ew = [s.svid for s in live if abs(J.ewma.get(s.svid, 0)) > lim]
        if runs:
            alarm = Alarm(f"연속 {run_n}매", runs, "run")
        elif ew:
            alarm = Alarm("EWMA", ew, "ewma")
    if alarm:
        # 분류에 쓸 편차 벡터: 즉시 = 이번 매, 연속 = 최근 3매 평균, EWMA = EWMA 값. 판정 제외 센서는 0
        def pick(s: Sensor) -> float:
            if alarm.rule == "즉시":
                return z[s.svid]
            if alarm.rule == "EWMA":
                return J.ewma.get(s.svid, 0)
            return _lsum(h[s.svid] for h in J.hist) / len(J.hist)

        alarm.vec = {s.svid: 0 if s.svid in J.excluded else pick(s) for s in SENSORS}
    return z, out, alarm


# ---- 원인 분류 → 조치 (FMC-F002-AC3·AC5) ----
# recommend: requal(자동 재인증) | stop(장비 정지) | exclude(센서 판정 제외 후 계속) | continue(생산 계속)
CLASSES: dict[str, dict] = {
    "chamber": {"label": "챔버 상태", "recommend": "requal", "fix_by": "season",
                "why": "Vrms·Load·Tune·히터 출력·APC가 막 누적 방향으로 같이 움직임(기대값보다 빠름)",
                "checks": ["최근 세정·Precoat 이력 확인", "시즈닝 후 신호 기대값 복귀 확인", "파티클 확인"]},
    "part_heater": {"label": "부품 · 히터 열화", "recommend": "stop", "fix_by": "repair",
                    "why": "히터 온도는 정상인데 히터 출력만 계속 오름(같은 온도에 전력이 더 듦)",
                    "checks": ["히터 열선 저항 측정", "히터·척 접촉 상태 확인", "PM 이력·히터 사용 기간 확인"]},
    "temp_ctrl": {"label": "온도 제어 이상", "recommend": "stop", "fix_by": "repair",
                  "why": "히터 온도가 기대값을 벗어나고 출력이 반대로 움직임(제어기가 못 잡음)",
                  "checks": ["TC 접촉·저항 점검", "SSR·전력 조정기 점검", "과열 감지 TC와 값 비교"]},
    "part_mfc": {"label": "부품 · MFC", "recommend": "stop", "fix_by": "repair",
                 "why": "가스 유량 한 라인만 기대값을 벗어남",
                 "checks": ["MFC 영점·스팬 교정", "유량 검증(ROR)", "가스 라인 리크 체크"]},
    "leak": {"label": "리크 의심", "recommend": "stop", "fix_by": "repair",
             "why": "APC가 더 열리고(압력 유지) N 367 발광 또는 압력이 함께 오름",
             "checks": ["He 리크 체크", "O-ring·밸브 시트 점검", "베이스 압력 확인"]},
    "rf_match": {"label": "RF 정합 이상", "recommend": "stop", "fix_by": "repair",
                 "why": "반사파가 오르고 Vrms는 오르지 않음(막 누적과 다른 패턴)",
                 "checks": ["매처 Load/Tune 위치·모터 확인", "동축 커넥터 점검", "발생기 출력 확인"]},
    "sensor_oes": {"label": "센서 · OES 창 오염 의심", "recommend": "exclude", "fix_by": "repair",
                   "why": "OES 세기만 내려가고 다른 센서는 정상. 공정 이상보다 센서 이상 가능성",
                   "checks": ["뷰포트·광섬유 점검", "창 세정·교체", "다른 파장과 비율 비교(미수집)"]},
    "event_wafer": {"label": "웨이퍼 단발 이상 · Sliding 의심", "recommend": "continue", "fix_by": "none",
                    "why": "한 매에서 Vrms·Load가 같이 떨어지고 반사파가 오름",
                    "checks": ["해당 웨이퍼 두께·파티클 계측", "이송 로봇·리프트 핀 점검", "다음 웨이퍼 정상 여부 확인"]},
    "unknown": {"label": "분류 불가", "recommend": "stop", "fix_by": "repair",
                "why": "정해진 패턴과 맞지 않음",
                "checks": ["센서별 추세 확인", "최근 정비 이력 확인", "담당 엔지니어 판단"]},
}
RECOMMEND_TEXT = {
    "requal": "자동 재인증 대상(챔버 상태) — 시즈닝 후 신호 회복 확인",
    "stop": "장비 정지 후 점검",
    "exclude": "해당 센서 판정 제외 후 생산 계속, 센서 점검",
    "continue": "생산 계속, 해당 웨이퍼 계측",
}

# 원인별 편차 패턴(σ 단위). 챔버 누적은 강의 층당 기울기 비율 [근거] 04차시 p.16, 나머지는 물리적 방향 [가정값].
PATTERNS: dict[str, list[dict[int, float]]] = {
    "chamber": [{1001: 1.25, 1012: 0.75, 1013: -0.45, 1010: 1.67, 1011: 0.5}],
    "part_heater": [{1010: 1}, {1004: -0.8, 1010: 1}],
    "temp_ctrl": [{1004: 0.8, 1010: -1}, {1004: 1}],
    "part_mfc": [{2001: 1}, {2001: -1}, {2002: 1}, {2002: -1}],
    "leak": [{1011: 2, 9701: 1.5, 1003: 0.4}, {1011: 1, 1003: 0.3}],
    "rf_match": [{1006: 0.83, 1013: 0.6}, {1006: 0.83, 1013: -0.6}, {1006: 1}],
    "sensor_oes": [{9701: -1}],
    "event_wafer": [{1001: -12.5, 1012: -5, 1006: 5}],
}
MIN_COS = 0.6  # 이보다 닮지 않으면 분류 불가(FMC-F002-AC3)


def cosine(vec: dict, pat: dict) -> float:
    dot = nv = np_ = 0.0
    for s in SENSORS:
        a, b = vec.get(s.svid, 0), pat.get(s.svid, 0)
        dot += a * b
        nv += a * a
        np_ += b * b
    return dot / math.sqrt(nv * np_) if nv and np_ else 0


def classify_detail(alarm: Alarm | None) -> dict:
    vec = alarm.vec if alarm else {}
    ranking = [{"cls": c, "score": max(cosine(vec, p) for p in pats)} for c, pats in PATTERNS.items()]
    ranking.sort(key=lambda r: -r["score"])  # 안정 정렬 — 같은 점수면 PATTERNS 순서(JS sort와 같음)
    top = ranking[0]
    return {"cls": top["cls"] if top["score"] >= MIN_COS else "unknown", "score": top["score"], "ranking": ranking}


def classify(alarm: Alarm | None) -> str:
    return classify_detail(alarm)["cls"]


# ---- 재인증: 매수 고정이 아니라 신호 회복으로 통과 [가정값] ----
RECOVER = {"min": 2, "need": 2, "tol": 2, "allK": 2.5, "max": 12}


def recovery_score(z: dict[int, float], excluded: set[int] = frozenset()) -> dict:
    p = PATTERNS["chamber"][0]
    dot = np_ = 0.0
    for v in sorted(p):  # JS Object.entries — 정수 키 오름차순
        if v not in excluded:
            w = p[v]
            dot += z[v] * w
            np_ += w * w
    worst = dot / math.sqrt(np_) if np_ else 0
    all_in = all(s.svid in excluded or abs(z[s.svid]) <= RECOVER["allK"] for s in SENSORS)
    return {"worst": worst, "ok": all_in and worst <= RECOVER["tol"]}


# ---- 보상 제안(제안만, 자동 적용 안 함) [근거] 04차시 p.16, 10시 정리본 ----
COMP = {"thk_per_wafer": 2.9, "vrms_per_wafer": 0.33, "watt_per_ang": 5 / 4}


def compensation(since: float, vrms_resid: float = 0) -> dict:
    thk = COMP["thk_per_wafer"] * since + (vrms_resid * COMP["thk_per_wafer"]) / COMP["vrms_per_wafer"]
    return {"thk": thk, "power": -thk * COMP["watt_per_ang"]}


# ---- 수집 경로 판정(시제품 단순판 — 서비스는 judge.py를 쓴다. 시제품 시험 재현용) ----
HB = {"interval": 15, "delayed": 2, "down": 5}
HOPS = ["EQP", "LINK", "COL"]


def hop_state(age: float) -> str:
    return "down" if age > HB["down"] * HB["interval"] else "delayed" if age > HB["delayed"] * HB["interval"] else "ok"


def judge_path(ages: dict[str, float]) -> dict:
    hops = {h: hop_state(ages[h]) for h in HOPS}
    hop = next((h for h in reversed(HOPS) if hops[h] != "ok"), None)  # 수집기 쪽부터
    return {"state": hops[hop] if hop else "ok", "hop": hop, "hops": hops}


# ---- 이상 주입(시뮬레이션 — 시험용). f = {"type", "n"(주입 뒤 처리한 매수), "scale"(남은 세기)} ----
def _ramp(f, k):
    return k * (f["n"] + 1) * f["scale"]


def _chamber(f, svid, v):
    return v + {1001: 0.5, 1012: 0.15, 1013: -0.09, 1010: 0.5, 1011: 0.15}.get(svid, 0) * (f["n"] + 1) * f["scale"]


def _heater(f, svid, v):
    return v + _ramp(f, 0.12) if svid == 1010 else v


def _temp_ctrl(f, svid, v):
    return v + _ramp(f, 0.12) if svid == 1004 else v - _ramp(f, 0.3) if svid == 1010 else v


def _mfc(f, svid, v):
    return v * (1 + _ramp(f, 0.015)) if svid == 2001 else v


def _leak(f, svid, v):
    return v + {1011: 0.6, 9701: 1.2, 1003: 0.004}.get(svid, 0) * f["scale"]


def _rf(f, svid, v):
    return v + _ramp(f, 0.25) if svid == 1006 else v + _ramp(f, 0.12) if svid == 1013 else v


def _sliding(f, svid, v):
    return v if f["n"] != 0 else v + {1001: -5, 1012: -1.0, 1006: 1.5}.get(svid, 0)


def _oes(f, svid, v):
    return v * max(0.55, 1 - 0.045 * (f["n"] + 1) * f["scale"]) if svid == 9701 else v


FAULTS: dict[str, dict] = {
    "chamber": {"label": "챔버 상태 이상(막 누적 가속)", "cls": "chamber", "apply": _chamber},
    "heater_aging": {"label": "히터 열화(출력 상승)", "cls": "part_heater", "apply": _heater},
    "temp_ctrl": {"label": "온도 제어 이상(PV 상승·출력 하락)", "cls": "temp_ctrl", "apply": _temp_ctrl},
    "mfc": {"label": "NH3 MFC drift", "cls": "part_mfc", "apply": _mfc},
    "leak": {"label": "리크(APC 열림·N 367 상승)", "cls": "leak", "apply": _leak},
    "rf_match": {"label": "매처 이상(반사파 상승)", "cls": "rf_match", "apply": _rf},
    "sliding": {"label": "웨이퍼 단발 이상(Sliding)", "cls": "event_wafer", "apply": _sliding},
    "oes": {"label": "OES 창 오염(센서 이상)", "cls": "sensor_oes", "apply": _oes},
}
PATH_FAULTS = {
    "link": {"label": "통신 끊김(LINK)", "hop": "LINK", "kind": "down"},
    "eqp": {"label": "장비 PC 무응답", "hop": "EQP", "kind": "down"},
    "col": {"label": "수집기 장애(전 장비)", "hop": "COL", "kind": "down", "all": True},
    "delay": {"label": "통신 지연(LINK 45초)", "hop": "LINK", "kind": "delay", "delay_s": 45},
}


def gen_values(since: float, fault: dict | None, gauss, base: dict, faults: dict = FAULTS) -> dict[int, float]:
    values = {}
    for s in SENSORS:
        v = expected(s, since, base) + s.sd * gauss()
        if fault:
            v = faults[fault["type"]]["apply"](fault, s.svid, v)
        values[s.svid] = v
    return values
