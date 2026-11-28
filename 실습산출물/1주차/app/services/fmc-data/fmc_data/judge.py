# 출처(J-6 복사): 산출물/services/fmc-tracer/src/fmc_tracer/judge.py — 판정 로직은 글자 그대로 옮겼다(FMC-F001-AC1~AC3).
# 수정: 이 머리 주석 두 줄만. 규칙을 바꾸려면 정본(트레이서)부터 고친다.
"""구간 상태 판정과 끊김 구간 진단 — 순수 함수(DB·시계 없음).

판정(구간 하나)
    경과 = 판정 시각 - 마지막 수신 시각(수신 쪽 시계, received_ts)
    경과 > 기대 주기 × down_x    → down    ("끊김 의심")
    경과 > 기대 주기 × delayed_x → delayed ("지연")
    그 밖                        → ok
    되튐 방지: down·delayed에서 ok로 돌아갈 때는 연속 recover_k번 ok일 때만 바꾼다.

진단(설비 하나의 경로) — 신호가 흐르는 방향을 따른다.
    경로 = [설비, 통신, 수집기, 그 뒤 단계(BRONZE …)]. 관측점은 수집기다.
    · 수집기까지(설비·통신·수집기): 설비·통신의 heartbeat는 수집기 쪽으로 흘러와 관측된다.
      그래서 어떤 구간이 끊기면 그 구간과 **그보다 앞(설비 쪽)** 구간이 모두 조용해진다.
      → 조용한 구간 중 **가장 뒤(수집기 쪽)** 구간이 실제로 끊긴 곳이다.
    · 수집기 뒤(BRONZE …): 데이터가 앞에서 뒤로 흘러 도착을 보고한다.
      어떤 단계가 멈추면 그 단계와 **그보다 뒤** 단계가 조용해진다.
      → 수집기까지가 모두 정상일 때만 보고, 조용한 단계 중 **가장 앞** 단계가 끊긴 곳이다.
    (경로 앞에서부터 첫 이상 구간을 고르면, 통신이 끊겼을 때 설비가 끊긴 것으로 잘못 짚는다.)

    두 가지 보정(트레이서 불릿 첫 실행에서 찾은 결함, 2026-11-23)
    ① 주기가 다른 구간 — 설비 heartbeat(5초)가 통신 linktest(10초)보다 먼저 늦어 보인다.
       후보 구간 h보다 관측점 쪽 구간 Y를 차례로 본다.
         · Y도 자기 주기(×overdue_x)를 넘겨 조용하면 Y를 짚는다(h의 침묵은 Y 때문).
         · h의 다음 신호 차례(last_seen(h)+주기(h))가 지난 뒤에 Y 소식이 왔으면 Y는 살아 있다 → h 유지.
         · 둘 다 아니면 "확인 중(pending)" — Y의 다음 신호를 기다리며 알림을 미룬다.
       (첫 수정은 "last_seen(Y) > last_seen(h)면 Y 생존"이었다. 끊기기 직전 linktest가 0.05초 늦게 온 경우
        통신 끊김을 설비 지연으로 오진해, 이상 시각을 비켜 놓은 설정에서 드러났다.)
    ② 관측할 수 없던 시간 — 수집기가 꺼진 동안에는 그 앞 구간 신호를 받을 수 없다.
       그래서 앞 구간의 경과는 "뒤 구간이 다시 살아난 시각" 이후부터 센다(replay가 effective last_seen으로 넘긴다).
"""

from __future__ import annotations

from dataclasses import dataclass, field

OK, DELAYED, DOWN, UNKNOWN, PENDING = "ok", "delayed", "down", "unknown", "pending"
SEVERITY = {OK: 0, UNKNOWN: 0, DELAYED: 1, DOWN: 2}


@dataclass(frozen=True)
class Rules:
    delayed_x: float = 2.0
    down_x: float = 5.0
    recover_k: int = 2  # 되튐 방지: 연속 몇 번 ok여야 정상으로 돌아가나
    overdue_x: float = 1.5  # 보정 ①: 관측점 쪽 구간이 자기 주기의 몇 배를 넘겨도 소식이 없으면 그 구간을 짚나


def raw_state(gap_s: float | None, expected_s: float, rules: Rules) -> str:
    """경과 시간 하나로 정하는 순간 상태(되튐 방지 전)."""
    if gap_s is None:
        return UNKNOWN
    ratio = gap_s / expected_s
    if ratio > rules.down_x:
        return DOWN
    if ratio > rules.delayed_x:
        return DELAYED
    return OK


@dataclass
class HopState:
    """구간 하나의 표시 상태. 되튐 방지를 위해 연속 ok 횟수를 센다."""

    state: str = UNKNOWN
    ok_streak: int = 0

    def update(self, raw: str, rules: Rules) -> str:
        if raw == UNKNOWN:
            return self.state
        if raw == OK:
            self.ok_streak += 1
            if self.state in (OK, UNKNOWN) or self.ok_streak >= rules.recover_k:
                self.state = OK
        else:
            self.ok_streak = 0
            self.state = raw
        return self.state


@dataclass(frozen=True)
class Diagnosis:
    equipment_id: str
    hop_id: str | None  # None = 이상 없음
    state: str  # ok / delayed / down
    message: str


@dataclass
class PathSpec:
    equipment_id: str
    path: list[str]  # 설비 → … → 수집기 → 그 뒤 단계
    collector_id: str
    labels: dict[str, str] = field(default_factory=dict)


def diagnose(spec: PathSpec, states: dict[str, str], last_seen: dict | None = None,
             expected: dict | None = None, now=None, rules: Rules = Rules()) -> Diagnosis:
    """경로 위 구간 상태로 끊긴(늦은) 구간 하나를 짚는다. 규칙은 모듈 설명 참고.

    last_seen·expected·now를 주면 보정 ①(주기가 다른 구간)을 적용한다. last_seen은 보정 ②가 반영된 값이어야 한다.
    """
    ci = spec.path.index(spec.collector_id)
    upstream = spec.path[: ci + 1]  # 설비 … 수집기
    downstream = spec.path[ci + 1 :]  # 수집기 뒤

    def bad(h: str) -> bool:
        return states.get(h, UNKNOWN) in (DELAYED, DOWN)

    hit = next((h for h in reversed(upstream) if bad(h)), None)
    if hit is not None and last_seen is not None:
        st_hit = states[hit]
        hk = upstream.index(hit)
        for y in upstream[hk + 1 :]:  # hit보다 관측점 쪽
            ly, lh = last_seen.get(y), last_seen.get(hit)
            if ly is None or lh is None:
                continue
            if (now - ly).total_seconds() > expected[y] * rules.overdue_x:
                hit = y  # y도 자기 차례를 넘겨 조용하다 → 더 관측점 쪽인 y가 원인
                continue
            if (ly - lh).total_seconds() > expected[hit]:
                continue  # hit의 다음 신호 차례가 지난 뒤에도 y 소식이 왔다 → y는 살아 있다
            return Diagnosis(spec.equipment_id, None, PENDING,
                             f"{spec.equipment_id}: {hit}·{y} 중 어디인지 확인 중({y}의 다음 신호 대기)")
        states = {**states, hit: st_hit}
    if hit is None:
        hit = next((h for h in downstream if bad(h)), None)
    if hit is None:
        return Diagnosis(spec.equipment_id, None, OK, f"{spec.equipment_id}: 모든 구간 정상")
    st = states[hit]
    label = spec.labels.get(hit, hit)
    word = "끊김 의심" if st == DOWN else "지연"
    return Diagnosis(spec.equipment_id, hit, st, f"{spec.equipment_id}의 {hit}({label}) 구간 {word}")
