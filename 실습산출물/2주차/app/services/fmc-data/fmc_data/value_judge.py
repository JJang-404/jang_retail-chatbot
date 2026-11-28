"""Bronze trace → 웨이퍼 요약 → 값 판정(FMC-F002). 규칙은 value_model(시제품 E 이식), 이 모듈은 DB 행을 그 입력으로 바꾼다.

· 웨이퍼 값 = 판정 단계(FMC_VALUE_STEP, 기본 DEP)의 센서별 평균. 센서 하나라도 표본이 기준보다 적으면
  그 웨이퍼는 판정하지 않는다(경로 끊김으로 빠진 웨이퍼를 값 이상으로 잘못 보지 않게).
  기준(센서마다) = min(FMC_VALUE_MIN_SAMPLES, max(1, ⌊0.75 × 그 센서의 웨이퍼당 최대 표본 수⌋)).
  W1-P3-06: fmc-live는 센서마다 샘플링이 달라(히터 0.2 Hz·가스 0.5 Hz·RF 1 Hz) DEP 8초에 표본이 1~2·4·8개다.
  고정 6개면 실시간 웨이퍼를 하나도 판정하지 못해 센서별 기준으로 바꿨다. 1 Hz 샘플(최대 8개)은 ⌊6⌋ = 6으로 전과 같다.
· 기준선 = 첫 FMC_BASELINE_WAFERS매로 학습(시제품 learnBaseline: 값 − 기울기 × 세정 후 매수의 평균).
· 판정 상태(연속·EWMA)는 (설비, 챔버, 센서 계통)마다. 세정으로 세정 후 매수가 줄면 그 챔버의 모든 계통을 초기화
  (시제품 trial: since가 0이 되면 resetJudge). 알람이 난 계통은 그 계통만 초기화하고 이어서 본다(시제품: 사람 조치 뒤 다시 시작).
· W1-P3-06 Q(계약 0.3.0, 동시 다발 이상): 값 이상은 센서 계통(value_model.GROUPS: rf·gas·thermal·vacuum·oes)마다 따로 판정·추적한다.
  계통마다 같은 규칙(5σ 1개·4σ 2개·EWMA·연속 N매 — 그 계통 센서만)과 같은 코사인 분류(그 계통 편차만, 0.6 미만이면 '분류 불가'),
  시작 시각(ok → anomaly 전이)·영향 웨이퍼(그 뒤 알람 웨이퍼, 최근 50매)·복귀(알람 없는 웨이퍼 연속 recover_k매)를 따로 둔다(GroupTrack).
  예전에는 장비마다 Judge 하나·알람 하나라, 한 계통 알람이 다른 계통의 EWMA까지 지웠고 두 번째 이상이 가려졌다.
  웨이퍼가 '알람 웨이퍼'인 기준(KPI)은 계통 중 하나라도 알람.
· 응답 = anomalies(지금 이상인 계통 전부, |z| 큰 것부터) + 단일 필드(그 맨 앞, 하위 호환). 지금 이상이 없으면 단일 필드는
  가장 최근 알람 웨이퍼, 알람이 없으면 가장 최근 웨이퍼.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import timezone

from .value_model import (
    CLASSES, GROUP_OF, GROUPS, RECOMMEND_TEXT, SENSORS, SV, Alarm, Judge, classify_detail, expected, judge_wafer,
    learn_baseline,
)


@dataclass
class Wafer:
    wafer_id: str
    chamber_id: str | None
    since: int
    first_ts: object
    samples: dict[int, list[float]] = field(default_factory=dict)
    values: dict[int, float] = field(default_factory=dict)


def summarize(rows: list[tuple], min_samples: int) -> list[Wafer]:
    """rows = (wafer_id, chamber_id, since, svid, value, event_ts). 판정 가능한 웨이퍼만 처리 순서대로."""
    by: dict[str, Wafer] = {}
    for wid, ch, since, svid, value, ts in rows:
        w = by.get(wid)
        if w is None:
            w = by[wid] = Wafer(wid, ch, int(since or 0), ts)
        w.samples.setdefault(int(svid), []).append(float(value))
    most = {s.svid: max((len(w.samples.get(s.svid, [])) for w in by.values()), default=0) for s in SENSORS}
    need = {sv: min(min_samples, max(1, int(0.75 * m))) for sv, m in most.items()}
    out = []
    for w in sorted(by.values(), key=lambda x: x.first_ts):
        if all(len(w.samples.get(s.svid, [])) >= need[s.svid] for s in SENSORS):
            w.values = {s.svid: sum(w.samples[s.svid]) / len(w.samples[s.svid]) for s in SENSORS}
            out.append(w)
    return out


SCREEN_K = 4.0  # 기준선 후보 걸러내기: 중앙값에서 이 배수(× max(1.4826·MAD, 공칭 σ)) 넘게 떨어진 센서가 있으면 뺀다
MAD_TO_SD = 1.4826  # 정규분포에서 MAD → σ


def screen_values(resid: list[float], floor_sd: float, k: float = SCREEN_K) -> list[bool]:
    """값 목록(기울기 보정 뒤)마다 기준선에 써도 되나. 중앙값 ± k × max(1.4826·MAD, floor_sd) 안이면 True.
    3개 미만이면 모두 True(중앙값을 믿을 수 없다)."""
    if len(resid) < 3:
        return [True] * len(resid)
    med = statistics.median(resid)
    mad = statistics.median(abs(x - med) for x in resid) * MAD_TO_SD
    lim = k * max(mad, floor_sd)
    return [abs(x - med) <= lim for x in resid]


def screen_wafers(wafers: list[Wafer], k: float = SCREEN_K) -> list[Wafer]:
    """기준선 후보 웨이퍼 중 튀는 웨이퍼를 뺀다(W1-P3-06 O). 센서마다 (값 − 정상 기울기 × 세정 후 매수)를 보고, 한 센서라도
    중앙값에서 k × max(1.4826·MAD, 공칭 σ) 넘게 벗어나면 그 웨이퍼는 기준선에 쓰지 않는다.
    이유: 실시간 실행은 보존 60분 창의 처음 웨이퍼로 배우므로, 그 안에 앞선 주입(A06 등) 웨이퍼가 있으면 기준선이 끌려간다."""
    keep = [True] * len(wafers)
    for s in SENSORS:
        ok = screen_values([w.values[s.svid] - s.slope * w.since for w in wafers], s.sd, k)
        keep = [a and b for a, b in zip(keep, ok)]
    return [w for w, a in zip(wafers, keep) if a]


def group_judge(group: str) -> Judge:
    """계통 group만 보는 Judge(W1-P3-06 Q). 다른 계통 센서는 excluded(판정 제외)로 둔다 — value_model.judge_wafer는 제외 센서의
    연속·EWMA를 쌓지 않고 규칙(5σ·4σ·EWMA·run)에서 빼며 분류 벡터에서 0으로 두므로, 규칙·분류가 그 계통 편차만으로 돈다."""
    return Judge(excluded={s.svid for s in SENSORS if GROUP_OF[s.svid] != group})


def judge_groups(js: dict[str, Judge], values: dict[int, float], since: float, run_n: int | None,
                 base: dict | None) -> tuple[dict[int, float], dict[str, Alarm]]:
    """웨이퍼 1매를 계통마다 따로 판정. js = 계통 → Judge(없으면 만든다). 알람 난 계통의 Judge만 초기화(시제품: 조치 뒤 다시 시작)."""
    z: dict[int, float] = {}
    alarms: dict[str, Alarm] = {}
    for g in GROUPS:
        J = js.get(g)
        if J is None:
            J = js[g] = group_judge(g)
        z, _, a = judge_wafer(J, values, since, run_n, base)
        if a is not None:
            alarms[g] = a
            J.reset()
    return z, alarms


def severity(z: dict[int, float], a: Alarm) -> float:
    """알람의 심한 정도 = 알람 센서 중 가장 큰 |z|(계통 정렬 기준 — 계약 '심한 순: |z| 큰 것부터')."""
    return max(abs(z[v]) for v in a.svids)


@dataclass
class WaferResult:
    wafer: Wafer
    z: dict[int, float]
    alarm: Alarm | None  # 가장 심한 계통의 알람(하위 호환 — 웨이퍼 하나에 알람 하나로 보던 곳)
    alarms: dict[str, Alarm] = field(default_factory=dict)  # 계통 → 알람(W1-P3-06 Q)


def make_result(w: Wafer, z: dict[int, float], alarms: dict[str, Alarm]) -> WaferResult:
    top = max(alarms.values(), key=lambda a: severity(z, a)) if alarms else None
    return WaferResult(w, z, top, alarms)


def judge_wafers(wafers: list[Wafer], baseline_n: int, run_n: int | None) -> tuple[dict | None, list[WaferResult]]:
    if len(wafers) <= baseline_n:
        return None, []
    base = learn_baseline([{"since": w.since, "values": w.values} for w in wafers[:baseline_n]])
    judges: dict[str | None, dict[str, Judge]] = {}
    prev_since: dict[str | None, int] = {}
    results = []
    for w in wafers[baseline_n:]:
        js = judges.setdefault(w.chamber_id, {})
        if w.chamber_id in prev_since and w.since < prev_since[w.chamber_id]:
            for J in js.values():  # 세정 뒤 — 모든 계통의 누적 상태 초기화
                J.reset()
        prev_since[w.chamber_id] = w.since
        z, alarms = judge_groups(js, w.values, w.since, run_n or None, base)
        results.append(make_result(w, z, alarms))
    return base, results


AFFECTED_MAX = 50  # 계통마다 기억하는 영향 웨이퍼 수(계약 ValueAnomaly.affected_wafers '최근 50매 이내')


@dataclass
class GroupTrack:
    """값 이상 계통 하나의 상태(W1-P3-06 Q). 판정 루프와 루프 없는 계산이 같은 전이 규칙을 쓴다:
    ok → 첫 알람 웨이퍼에서 anomaly(since = 그 시각), 알람 없는 웨이퍼가 연속 recover_k매면 ok. recover_k가 없으면 복귀하지 않는다."""

    state: str = "ok"
    ok_streak: int = 0
    since: object = None
    affected: list[str] = field(default_factory=list)
    last: tuple[WaferResult, Alarm] | None = None  # 가장 최근 알람 웨이퍼와 그 계통 알람
    items: dict | None = None  # 판정 루프 재시작 뒤 ops.alert에서 되살린 7항목(last가 생기기 전까지 씀)

    def step(self, r: WaferResult, alarm: Alarm | None, recover_k: int | None, at) -> str | None:
        """웨이퍼 1매 반영. 전이가 있으면 'anomaly'·'ok', 없으면 None. at = 전이 시각(루프: 판정 시각, 계산: 웨이퍼 시작 시각)."""
        if alarm is not None:
            self.ok_streak = 0
            self.last = (r, alarm)
            if self.state != "anomaly":
                self.state, self.since, self.affected = "anomaly", at, [r.wafer.wafer_id]
                return "anomaly"
            self.affected = (self.affected + [r.wafer.wafer_id])[-AFFECTED_MAX:]
            return None
        if self.state == "anomaly":
            self.ok_streak += 1
            if recover_k and self.ok_streak >= recover_k:
                self.state, self.ok_streak, self.since, self.affected, self.last, self.items = "ok", 0, None, [], None, None
                return "ok"
        return None


def _iso(t) -> str | None:
    if t is None:
        return None
    if not hasattr(t, "astimezone"):
        return str(t)
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def anomaly_items(equipment_id: str, track: GroupTrack, base: dict | None, group: str) -> dict | None:
    """계통 하나의 ValueAnomaly(7항목 + group·since·affected_wafers). 최근 알람 웨이퍼 값 기준."""
    if track.last is not None:
        r, a = track.last
        items = alarm_items(equipment_id, r, base, a, group)
    elif track.items is not None:
        items = dict(track.items)
    else:
        return None
    items["group"] = group
    items["since"] = _iso(track.since)
    items["affected_wafers"] = list(track.affected) or ([items["wafer_id"]] if items.get("wafer_id") else [])
    return items


def anomaly_severity(items: dict) -> float:
    return max((abs(s.get("z") or 0.0) for s in items.get("sensors") or []), default=0.0)


def judgement(equipment_id: str, rows: list[tuple], baseline_n: int, run_n: int | None, min_samples: int,
              recover_k: int | None = None) -> dict:
    """루프 없는 값 판정(실행 DEP 표본 전체). anomalies = 지금 이상인 계통 전부(심한 순), 단일 필드 = 그 맨 앞(하위 호환).
    지금 이상인 계통이 없으면 단일 필드는 예전처럼 가장 최근 알람 웨이퍼(없으면 가장 최근 웨이퍼)."""
    wafers = summarize(rows, min_samples)
    base, results = judge_wafers(wafers, baseline_n, run_n)
    out = {"equipment_id": equipment_id, "alarm": False, "rule": None, "sensors": [], "anomalies": [],
           "wafers_judged": len(results), "baseline_wafers": min(baseline_n, len(wafers))}
    if not results:
        out["wafer_id"] = wafers[-1].wafer_id if wafers else None
        out["recommended_action"] = f"기준선 학습 중(정상 웨이퍼 {len(wafers)}/{baseline_n + 1}매) — 판정 전"
        out["auto_requalify"] = False
        return out
    tracks = {g: GroupTrack() for g in GROUPS}
    for r in results:
        for g in GROUPS:
            tracks[g].step(r, r.alarms.get(g), recover_k, r.wafer.first_ts)
    anomalies = [a for g in GROUPS if tracks[g].state == "anomaly"
                 for a in [anomaly_items(equipment_id, tracks[g], base, g)] if a is not None]
    anomalies.sort(key=lambda a: -anomaly_severity(a))  # 안정 정렬 — 같으면 GROUPS 순서
    out["anomalies"] = anomalies
    alarms = [r for r in results if r.alarm]
    if anomalies:
        pick, alarm = tracks[anomalies[0]["group"]].last
    elif alarms:
        pick, alarm = alarms[-1], alarms[-1].alarm
    else:
        pick, alarm = results[-1], None
    w = pick.wafer
    out["wafer_id"] = w.wafer_id
    out["chamber_id"] = w.chamber_id
    out["wafers_since_clean"] = w.since
    out["alarm_count"] = len(alarms)
    # W1-P3-06: 마지막 알람(어느 계통이든) 뒤 판정한 웨이퍼 수
    out["wafers_after_alarm"] = (len(results) - 1 - results.index(alarms[-1])) if alarms else None
    if alarm is not None:
        it = alarm_items(equipment_id, pick, base, alarm)
        c = CLASSES[it["classification"]["code"]]
        out.update({
            "alarm": True,
            "rule": it["rule"],
            "sensors": it["sensors"],
            "classification": it["classification"],
            "recommended_action": it["recommended_action"],
            "why": c["why"],
            "checks": c["checks"],
            # FMC-F002-AC5: 챔버 상태가 아니면 자동 재인증 0건. 이 API는 실행하지 않고 대상 여부만 알린다(조치는 사람이 고름)
            "auto_requalify": it["auto_requalify"],
        })
    else:  # 알람 없음 — 가장 많이 벗어난 센서 1개를 참고로
        v = max(SENSORS, key=lambda s: abs(pick.z[s.svid])).svid
        out["sensors"] = [{"svid": v, "name": SV[v].name, "value": round(w.values[v], 4),
                           "expected": round(expected(SV[v], w.since, base), 4), "z": round(pick.z[v], 3)}]
        out.update({"recommended_action": "생산 계속(값 이상 없음)", "auto_requalify": False})
    return out


def alarm_items(equipment_id: str, r: WaferResult, base: dict | None, alarm: Alarm | None = None,
                group: str | None = None) -> dict:
    """값 이상 알람 7항목(FMC-F008-AC2: 장비·원인 분류·센서·값·기대값·판정 규칙·권장 조치) — 판정 루프가 ops.alert에 싣는다.
    alarm = 계통 알람(없으면 r.alarm — 가장 심한 계통). 센서가 여럿이면 sensors 전부, 대표(sensor·value·expected)는 |z| 최대.
    group = 그 알람의 계통(없으면 대표 센서의 계통)."""
    w, a = r.wafer, alarm or r.alarm
    sensors = [{"svid": v, "name": SV[v].name, "value": round(w.values[v], 4),
                "expected": round(expected(SV[v], w.since, base), 4), "z": round(r.z[v], 3)} for v in a.svids]
    top = max(sensors, key=lambda s: abs(s["z"]))
    det = classify_detail(a)
    c = CLASSES[det["cls"]]
    return {"equipment_id": equipment_id,
            "classification": {"label": c["label"], "code": det["cls"], "similarity": round(det["score"], 4),
                               "is_chamber_state": det["cls"] == "chamber"},
            "sensor": top["name"], "svid": top["svid"], "value": top["value"], "expected": top["expected"],
            "rule": a.contract_rule, "recommended_action": RECOMMEND_TEXT[c["recommend"]],
            "wafer_id": w.wafer_id, "chamber_id": w.chamber_id, "sensors": sensors,
            "auto_requalify": det["cls"] == "chamber", "group": group or GROUP_OF[top["svid"]]}
