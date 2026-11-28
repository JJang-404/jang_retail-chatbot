"""벽시계 판정 루프(W1-P3-06 §2) — 5초마다 실시간 실행(run_id 기본 ``live``)을 판정해 ops.alert에 상태 전이를 남긴다.

켜기: ``FMC_JUDGE_LOOP=1``(fmc-data 서버 안 백그라운드 스레드). 주기 FMC_JUDGE_PERIOD_S(기본 5초 — W1-P3-06 K에서 15 → 5),
run_id = FMC_RUN_ID 또는 'live'.
한 주기(판정 시각 = 지금):
  1. 경로: ``FmcData.path_snapshot(fresh=True)``(조회 API와 같은 판정, 입력은 path_store 메모리 + 새 행) → 원인 판정이
     바뀌면 상태 전이 행(alerts.AlertRecorder — 적재 Job과 같은 규칙, FMC-F001-AC4 5항목: 설비·구간·이전 상태·이후 상태·시각).
     값 판정·알람 쓰기까지 끝낸 뒤 그 스냅숏을 게시한다 → 조회 API(라인 현황·장비 8대·경로·장비 스냅숏)가 같은 결과를 쓴다.
  2. 값: 새로 끝난 웨이퍼만 값 판정(value_judge와 같은 규칙: DEP 평균 → 기준선(처음 FMC_LOOP_BASELINE_WAFERS매, 기본 25) →
     5σ·4σ·EWMA → 코사인 분류).
     기준선 웨이퍼(W1-P3-06 O): 정상 웨이퍼만 — 처음 2n매 후보에서 튀는 웨이퍼(value_judge.screen_wafers: 센서마다 중앙값
     ± 4 × max(1.4826·MAD, 공칭 σ) 밖)를 빼고, 기동 뒤 모으는 웨이퍼는 주입 정답이 '이상'·'모름'이면 뺀다.
     알람 웨이퍼(센서·규칙)와 기준선에서 뺄 웨이퍼를 설비마다 기억한다(wafer_marks) → 추세(/trend)가 같은 기준선 웨이퍼를 고르고
     루프가 알람 낸 웨이퍼를 같은 센서에 적색으로 표시한다(monitor).
     W1-P3-06 Q(계약 0.3.0): 값 판정·상태는 센서 계통(rf·gas·thermal·vacuum·oes)마다 따로(value_judge.judge_groups·GroupTrack).
     계통 값 상태 ok → anomaly 전이에 7항목(FMC-F008-AC2) + group·since·affected_wafers 1행, 그 계통 알람 없는 웨이퍼가
     연속 FMC_RECOVER_K매면 anomaly → ok 1행(alerts.value_alert_row, hop_id 'VALUE', message JSON에 group).
     한 장비에 계통 여러 개가 동시에 anomaly일 수 있고, 한 계통이 복귀해도 다른 계통은 그대로다.
  3. KPI: 판정 웨이퍼 수·오경보율(웨이퍼 단위)·탐지율(주입 건 단위)·탐지 지연. 알람 웨이퍼 = 계통 중 하나라도 알람 난 웨이퍼.
     · 오경보율(fp_rate) = 정답 '정상'인데 알람 난 웨이퍼 수 / 정답을 아는 판정 웨이퍼 수(정상 + 이상).
       현장 FP% 정의대로 웨이퍼 단위 그대로다. 주입 중 웨이퍼는 서서히 벗어나는 중이라도 정답이 '이상'이라 분자에 들어가지 않는다.
     · 탐지율(detection_rate, W1-P3-06 R·계약 0.3.0) = 알람이 난 주입 **건** / 셀 수 있는 주입 건(detected_events / injected_events).
       정본 FMC-F002-AC4 '이상 8종 **각각** 탐지율'이 건 단위다. 값 이상은 서서히 진행하므로(FMC-F008-AC5 개정) 주입 직후
       아직 작게 벗어난 웨이퍼까지 '놓쳤다'로 세면 정상 동작이 낮은 탐지율로 보인다.
     · 주입 건 1건 = (설비, 종류, since). 그 건의 판정 웨이퍼 = 그 건 때문에 정답이 '이상'인 판정 웨이퍼(t0가 그 건의 창 안).
       셀 수 있는 건 = 알람이 났거나(탐지), 해제됐거나(건이 끝남), 판정 웨이퍼가 FMC_KPI_EVENT_WAFERS매(기본 10 — AC5
       '드리프트 3종은 10매 이내 탐지' 기한) 이상인 건. 방금 주입돼 아직 기한 전인 건은 세지 않는다(미탐지가 아니다).
       A05는 단발이라 1매면 끝난 건으로 센다. 판정 웨이퍼 0매인 건(주입 직후·해제 직후)은 세지 않는다.
     · 탐지 지연(detect_delay_wafers_p50) = 탐지된 건마다 '그 건의 몇 번째 판정 웨이퍼에서 처음 알람이 났나'의 중앙값(1 = 첫 매).
     · 한 장비에 건이 여럿 동시에 켜져 있으면 알람을 어느 건이 냈는지 계약(equipment_id·kind·since)만으로는 가릴 수 없다 →
       그 웨이퍼를 포함하는 건 모두에 탐지로 센다(종류 → 센서 계통 지도는 fmc-live 쪽 지식이라 여기에 복제하지 않는다).
     · 정답은 FMC_LIVE_URL의 ``GET /demo/state`` injected[{equipment_id, kind, since}] — ``path:``로 시작하지 않는 종류
       (A05~A08, 추가 종류 chamber 등)를 값 이상으로 본다. 루프는 주입을 **이력**으로 기억한다(처음 본 since, 마지막으로 켜져
       있던 주기, 꺼진 것을 본 주기). W1-P3-06 K: 예전에는 '지금 켜진 주입'만 봐서, 해제 뒤 판정된 주입 웨이퍼(값 이상)가
       정답 '정상'으로 세어져 정상 운전 오경보율이 1.2 %로 나왔다.
     · 웨이퍼(첫 DEP 표본 시각 t0)의 정답: since ≤ t0 < (꺼진 것을 본 시각)이면 이상(A05는 주입 뒤 첫 1매만).
       t0가 '마지막으로 켜져 있던 주기 ~ 꺼진 것을 본 주기' 사이(해제 시각을 모름)거나 해제 뒤 CLEAR_TAIL_S초 안
       (EWMA에 남은 주입 편차가 다음 웨이퍼에서 알람으로 나올 수 있음)이면 정답 모름. fmc-live를 못 읽어도 정답 모름.
재시작(2026-11-28 실측으로 고친 2건 — 정상 장비 2대가 영구 알람, fp_rate 0.259):
  ① 상태 되살리기: 처음 주기 전에 ops.alert의 (설비, 구간)별·값은 (설비, 계통)별 마지막 행으로 상태를 되살려 같은 전이를
     다시 쓰지 않는다. **복귀는 되살린 상태에도 똑같이 돈다** — 기준선을 배우는 동안에는 판정을 못 하지만, 기준선 후보로
     받아들인 웨이퍼(기동 뒤 + 주입 정답 '정상')를 '알람 없는 웨이퍼'로 세어 FMC_RECOVER_K매면 anomaly → ok를 쓴다
     (_recover_unjudged). 그러지 않으면 기준선 학습보다 재시작이 잦은 장비는 영원히 anomaly로 남는다.
  ② 기준선 오염: FMC_LOOP_BASELINE_FROM_START=1(기본)이면 기준선을 **루프가 뜬 뒤에 시작한 웨이퍼**로만 배운다(_prestart).
     run_id `live`는 프로세스를 다시 떠도 이어지는데 fmc-live는 주입 이력을 비우고 다시 뜨므로, 지난 수명에 주입 중이던
     웨이퍼가 DB에 남아 있어도 정답이 '정상'으로 보이고 screen_wafers(중앙값 ± 4 × MAD)는 후보 전체가 같은 쪽으로 쏠린
     드리프트를 걸러내지 못한다. 그 행으로 배운 기준선 위에서는 정상 데이터가 수십 σ로 읽힌다(실측 EQP-06 +42.8σ).
     **대가**: 재시작마다 FMC_LOOP_BASELINE_WAFERS매(기본 25매 — 웨이퍼 15초면 약 6분) 동안 값 판정이 없다. 그 사이를
     조용히 '정상'으로 보여 주지 않으려고 KPI·판정 응답에 baseline{state,wafers,need,note}를 싣는다(baseline_status,
     계약 0.3.0 BaselineProgress: state='learning', note='기준선 학습 중 (n/25매)'). 0으로 끄면 예전처럼 즉시 판정한다.
웨이퍼 '끝남': 가져온 행 중 가장 새 웨이퍼가 아니거나, 마지막 DEP 표본 뒤 FMC_WAFER_SETTLE_S초가 지남.
조회 창: 수신 시각 기준 최근 FMC_JUDGE_LOOKBACK_S초(인덱스 equipment_id·received_ts). 창 아래 끝 30초 안에서
시작한 웨이퍼는 일부 행이 창 밖일 수 있어 판정하지 않는다(처음 주기만 해당 — 그 뒤는 이미 본 웨이퍼).
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .alerts import VALUE_ANOMALY, VALUE_HOP, VALUE_OK, AlertRecorder, value_alert_row, value_states
from .judge import OK
from .loader import parse_ts
from .service import FmcData
from .value_judge import (
    GroupTrack, Wafer, WaferResult, anomaly_items, anomaly_severity, judge_groups, make_result, screen_wafers, summarize,
)
from .value_model import GROUPS, learn_baseline

log = logging.getLogger("fmc_data.loop")
SINGLE_WAFER_KINDS = ("A05",)  # fmc-live: Sliding은 주입 뒤 첫 웨이퍼 1매만 이상
EDGE_S = 30.0
CLEAR_TAIL_S = 30.0  # 주입 해제 뒤 이 시간 안에 시작한 웨이퍼는 KPI 정답 모름(웨이퍼 2매 — EWMA 꼬리)
MARKS_MAX = 2000  # 설비마다 기억하는 알람·제외 웨이퍼 수(웨이퍼 15초 → 약 8시간)


@dataclass
class Injection:
    """KPI 정답용 주입 이력 1건. off = 꺼진 것을 처음 본 주기 시각(None = 아직 켜짐), last_on = 마지막으로 켜져 있던 주기 시각.

    건 단위 탐지율(W1-P3-06 R): judged = 이 건 때문에 정답 '이상'이 된 판정 웨이퍼 수,
    detect_at = 그중 처음 알람이 난 웨이퍼의 번째 수(1 = 첫 매, None = 아직 못 잡음)."""

    equipment_id: str
    kind: str
    since: datetime | None
    since_raw: str
    last_on: datetime
    off: datetime | None = None
    judged: int = 0
    detect_at: int | None = None


@dataclass
class EqValue:
    base: dict | None = None
    pool: list[Wafer] = field(default_factory=list)
    judges: dict = field(default_factory=dict)  # 챔버 → {계통: Judge}
    prev_since: dict = field(default_factory=dict)
    seen: dict[str, datetime] = field(default_factory=dict)
    groups: dict[str, GroupTrack] = field(default_factory=lambda: {g: GroupTrack() for g in GROUPS})  # 계통 → 값 상태
    started: bool = False
    flags: dict[str, dict] = field(default_factory=dict)  # 알람 웨이퍼 → {"rule", "svids", "rules": {svid: 규칙}}
    skip: dict[str, bool] = field(default_factory=dict)  # 기준선에 쓰지 않을 웨이퍼(알람·정답 이상/모름·걸러낸 것)

    def mark_skip(self, wafer_id: str) -> None:
        self.skip[wafer_id] = True
        if len(self.skip) > MARKS_MAX:
            self.skip.pop(next(iter(self.skip)))

    @property
    def state(self) -> str:
        """설비 값 상태(하위 호환) — 계통 중 하나라도 anomaly면 anomaly."""
        return VALUE_ANOMALY if any(t.state == VALUE_ANOMALY for t in self.groups.values()) else VALUE_OK

    def mark_alarm(self, wafer_id: str, rule: str, svids: list[int], rules: dict[int, str] | None = None) -> None:
        self.flags[wafer_id] = {"rule": rule, "svids": list(svids), "rules": dict(rules or {})}
        if len(self.flags) > MARKS_MAX:
            self.flags.pop(next(iter(self.flags)))
        self.mark_skip(wafer_id)


@dataclass
class Kpi:
    judged: int = 0
    alarms: int = 0
    normal: int = 0
    false_alarms: int = 0
    abnormal: int = 0
    unknown: int = 0


class JudgeLoop:
    def __init__(self, svc: FmcData, run_id: str, live_state=None):
        self.svc, self.repo, self.s = svc, svc.repo, svc.s
        self.run_id = run_id
        self.rec = AlertRecorder()
        self.values: dict[str, EqValue] = {}
        self.k = Kpi()
        self._single_used: set[tuple[str, str]] = set()  # (설비, 주입 시각) — A05 첫 웨이퍼를 이미 셌나
        self.injections: dict[tuple[str, str, str], Injection] = {}  # (설비, 종류, since) → 이력
        self.live_ok = False  # 이번 주기에 fmc-live 정답을 읽었나
        self._live_state = live_state if live_state is not None else self._fetch_live_state
        self._seeded = False
        self._marks_lock = threading.Lock()  # wafer_marks(조회 스레드)와 루프 스레드
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.ticks = 0
        self.last_tick: datetime | None = None
        self.last_error: str | None = None
        self.started_at: datetime | None = None

    # ---------- 상태 복원 ----------
    def seed(self) -> None:
        rows = self.repo.last_alert_states(self.run_id)
        latest_path: dict[str, dict] = {}
        for eq, per in value_states(rows).items():  # 계통마다 마지막 VALUE 행
            st = self.values.setdefault(eq, EqValue())
            for g, a in per.items():
                if g not in st.groups or a["to_state"] != VALUE_ANOMALY:
                    continue
                t = st.groups[g]
                items = a["msg"].get("items") or None
                t.state, t.since, t.items = VALUE_ANOMALY, a["at_ts"], items
                t.affected = list((items or {}).get("affected_wafers") or [])
        for a in rows:
            if a["hop_id"] == VALUE_HOP:
                continue
            if a["hop_id"]:
                cur = latest_path.get(a["equipment_id"])
                if cur is None or a["at_ts"] > cur["at_ts"]:
                    latest_path[a["equipment_id"]] = a
        for eq, a in latest_path.items():
            self.rec.last[eq] = (a["hop_id"], a["to_state"]) if a["to_state"] != OK else (None, OK)
        self._seeded = True

    # ---------- 한 주기 ----------
    def tick(self, now: datetime) -> list[dict]:
        if self.started_at is None:
            self.started_at = now  # start() 없이 tick만 부르는 쓰임(시험·한 번 판정)도 '기동 시각'을 갖는다
        if not self._seeded:
            self.seed()
        injected = self._live_state()
        self._track(injected, now)
        snap = self.svc.path_snapshot(self.run_id, now, fresh=True, publish=False)
        rows: list[dict] = []
        for eq in snap.equipment_ids:
            r = snap.results[eq]
            rows += self.rec.observe(now, eq, r.diagnosis, {h.hop_id: h.label for h in r.hops})
            rows += self._value(eq, now, injected)
        if rows:
            self.repo.insert_alerts(self.run_id, rows)
            for row in rows:
                log.info("알람", extra={"equipment_id": row["equipment_id"], "hop_id": row["hop_id"],
                                        "from_state": row["from_state"], "to_state": row["to_state"]})
        self.svc.publish_snapshot(snap)  # 알람까지 쓴 뒤 게시 — 조회 API가 같은 주기의 경로·값 상태를 본다
        self.ticks += 1
        self.last_tick = now
        return rows

    def _track(self, injected, now: datetime) -> None:
        """주입 이력 갱신(KPI 정답). 못 읽은 주기는 아무것도 바꾸지 않는다."""
        self.live_ok = injected is not None
        if injected is None:
            return
        on = set()
        for i in injected:
            kind = str(i.get("kind", ""))
            eq = i.get("equipment_id")
            if not eq or not kind:
                continue
            key = (eq, kind, str(i.get("since")))
            on.add(key)
            inj = self.injections.get(key)
            if inj is None:
                self.injections[key] = Injection(eq, kind, _since(i), str(i.get("since")), now)
            else:
                inj.last_on, inj.off = now, None
        for key, inj in self.injections.items():
            if key not in on and inj.off is None:
                inj.off = now

    def _complete(self, rows: list[tuple], now: datetime) -> list[Wafer]:
        ws = summarize(rows, self.s.value_min_samples)
        if not ws:
            return []
        last_ts: dict[str, datetime] = {}
        for wid, *_rest, ts in rows:
            last_ts[wid] = max(last_ts.get(wid, ts), ts)
        newest = max(last_ts, key=last_ts.get)
        settle = timedelta(seconds=self.s.wafer_settle_s)
        return [w for w in ws if w.wafer_id != newest or now - last_ts[w.wafer_id] >= settle]

    def _value(self, eq: str, now: datetime, injected) -> list[dict]:
        st = self.values.setdefault(eq, EqValue())
        n = self.s.loop_baseline_wafers
        lo = now - timedelta(seconds=self.s.judge_lookback_s)
        if not st.started:  # 처음 주기 — 기준선은 그 실행 처음 웨이퍼로(FMC_LOOP_BASELINE_FROM_START=0일 때만)
            st.started = True
            anchor = self.repo.run_anchor(self.run_id)
            if anchor is not None and st.base is None and not self.s.loop_baseline_from_start:
                until = min(now, anchor + timedelta(seconds=self.s.baseline_scan_s))
                first = self._complete(self.repo.value_rows(self.run_id, eq, self.s.value_step, until,
                                                            rx_from=anchor - timedelta(seconds=60)), now)
                cand = first[: 2 * n]
                kept = screen_wafers(cand)
                st.pool = kept[:n]
                with self._marks_lock:
                    for w in cand:
                        if w not in kept:
                            st.mark_skip(w.wafer_id)
                for w in st.pool:
                    st.seen[w.wafer_id] = now
                if len(st.pool) >= n:
                    st.base = learn_baseline([{"since": w.since, "values": w.values} for w in st.pool])
            # 실행이 창보다 오래됐으면 창 아래 끝 웨이퍼는 일부 행이 창 밖일 수 있다
            edge = lo + timedelta(seconds=EDGE_S) if anchor is None or anchor < lo + timedelta(seconds=EDGE_S) else None
        else:
            edge = None
        rows = self.repo.value_rows(self.run_id, eq, self.s.value_step, now, rx_from=lo)
        out: list[dict] = []
        for w in self._complete(rows, now):
            if w.wafer_id in st.seen:
                continue
            st.seen[w.wafer_id] = now
            if edge is not None and w.first_ts < edge:
                continue  # 창 아래 끝 — 일부 행이 빠졌을 수 있음
            if st.base is None:
                if self._prestart(w):
                    with self._marks_lock:
                        st.mark_skip(w.wafer_id)  # 기동 전 웨이퍼 — 정답을 알 수 없다(FMC_LOOP_BASELINE_FROM_START)
                    continue
                if injected is not None and self._truth(eq, w, injected) is not False:
                    with self._marks_lock:
                        st.mark_skip(w.wafer_id)  # 주입 중(또는 해제 직후) 웨이퍼 — 기준선에 쓰지 않는다
                    continue
                st.pool.append(w)
                out += self._recover_unjudged(st, eq, w, now)  # 되살린 이상 상태도 판정 중과 같은 복귀 규칙으로
                if len(st.pool) >= n:
                    kept = screen_wafers(st.pool)
                    with self._marks_lock:
                        for x in st.pool:
                            if x not in kept:
                                st.mark_skip(x.wafer_id)
                    st.pool = kept[:n]
                    if len(st.pool) >= n:
                        st.base = learn_baseline([{"since": x.since, "values": x.values} for x in st.pool])
                continue
            res = self._judge_one(st, w)
            truth = self._count(eq, w, res, injected)
            with self._marks_lock:
                if res.alarm is not None:
                    rules = {v: a.contract_rule for a in res.alarms.values() for v in a.svids}
                    st.mark_alarm(w.wafer_id, res.alarm.contract_rule, list(rules), rules)
                elif injected is not None and truth is not False:
                    st.mark_skip(w.wafer_id)
                for g in GROUPS:  # 계통마다 따로 전이(W1-P3-06 Q)
                    t = st.groups[g]
                    moved = t.step(res, res.alarms.get(g), self.s.recover_k, now)
                    if moved == VALUE_ANOMALY:
                        out.append(value_alert_row(now, eq, VALUE_ANOMALY, anomaly_items(eq, t, st.base, g), g))
                    elif moved == VALUE_OK:
                        out.append(value_alert_row(now, eq, VALUE_OK, None, g))
        cutoff = now - timedelta(seconds=max(self.s.judge_lookback_s * 3, 600))
        st.seen = {k: v for k, v in st.seen.items() if v >= cutoff}
        return out

    def _prestart(self, w: Wafer) -> bool:
        """루프가 뜨기 전에 시작한 웨이퍼인가(FMC_LOOP_BASELINE_FROM_START). 그런 웨이퍼는 주입 정답을 알 수 없다 —
        run_id ``live``는 프로세스를 다시 떠도 이어지지만 fmc-live는 주입 이력을 비우고 다시 뜨므로, 지난 수명에 주입
        중이던 웨이퍼도 ``/demo/state``에는 없어 '정상'으로 보인다. screen_wafers는 중앙값 기준이라 후보 전체가 같은 쪽으로
        쏠린 드리프트는 걸러내지 못한다 → 기준선에 쓰면 정상 데이터가 수십 σ로 읽힌다(2026-11-28 실측 EQP-06 +42.8σ)."""
        return (self.s.loop_baseline_from_start and self.started_at is not None
                and isinstance(w.first_ts, datetime) and w.first_ts < self.started_at)

    def _recover_unjudged(self, st: EqValue, eq: str, w: Wafer, now: datetime) -> list[dict]:
        """기준선을 배우는 동안(아직 값 판정을 못 하는 동안)에도 복귀를 돌린다 — 재시작 때 ops.alert에서 되살린 이상 상태(seed)가
        메모리 상태와 **똑같이** 알람 없는 웨이퍼 FMC_RECOVER_K매로 ok로 돌아가게.
        이 웨이퍼는 기준선 후보로 받아들인 것 = 기동 뒤 + 주입 정답 '정상' → 그 계통에 알람이 없는 웨이퍼로 본다.
        이게 없으면 기준선 학습(기본 25매) 동안 복귀가 멈추고, 그보다 자주 재시작하는 장비는 영원히 anomaly로 남는다."""
        if all(t.state != VALUE_ANOMALY for t in st.groups.values()):
            return []
        res = make_result(w, {}, {})  # 알람 없음 — GroupTrack.step은 알람이 없으면 z를 보지 않는다
        out: list[dict] = []
        with self._marks_lock:
            for g in GROUPS:
                if st.groups[g].step(res, None, self.s.recover_k, now) == VALUE_OK:
                    out.append(value_alert_row(now, eq, VALUE_OK, None, g))
        return out

    def baseline_status(self, eq: str | None = None) -> dict:
        """값 기준선 학습 상태(계약 BaselineProgress). eq를 주면 그 설비, 없으면 라인 전체(아직 배우는 중인 설비 수).
        state='learning'이면 그 설비는 아직 값 판정을 하지 않는다 — 화면·KPI가 '정상'과 구분하라고 내보낸다."""
        n = self.s.loop_baseline_wafers
        if eq is not None:
            st = self.values.get(eq)
            ready = st is not None and st.base is not None
            return _baseline_dict(ready, n if ready else (0 if st is None else len(st.pool)), n)
        learning = [st for st in self.values.values() if st.base is None]
        ready = bool(self.values) and not learning
        got = n if ready else (min(len(st.pool) for st in learning) if learning else 0)
        return {**_baseline_dict(ready, got, n), "equipment_learning": len(learning)}

    def _judge_one(self, st: EqValue, w: Wafer) -> WaferResult:
        """value_judge.judge_wafers 반복 몸통과 같은 순서(세정 뒤 모든 계통 초기화 → 계통마다 판정 → 알람 난 계통만 초기화)."""
        js = st.judges.setdefault(w.chamber_id, {})
        if w.chamber_id in st.prev_since and w.since < st.prev_since[w.chamber_id]:
            for J in js.values():
                J.reset()
        st.prev_since[w.chamber_id] = w.since
        z, alarms = judge_groups(js, w.values, w.since, self.s.run_rule_n or None, st.base)
        return make_result(w, z, alarms)

    def value_anomalies(self, eq: str) -> list[dict]:
        """지금 이상인 계통 전부(ValueAnomaly — 7항목 + group·since·affected_wafers, 최근 알람 웨이퍼 값), |z| 큰 것부터."""
        st = self.values.get(eq)
        if st is None:
            return []
        with self._marks_lock:
            out = [a for g, t in st.groups.items() if t.state == VALUE_ANOMALY
                   for a in [anomaly_items(eq, t, st.base, g)] if a is not None]
        out.sort(key=lambda a: -anomaly_severity(a))
        return out

    def wafer_marks(self, eq: str) -> tuple[dict[str, dict], set[str]]:
        """(알람 웨이퍼 → {rule, svids}, 기준선에 쓰지 않을 웨이퍼) — 추세가 판정 루프와 같은 웨이퍼를 적색·제외로 본다."""
        st = self.values.get(eq)
        if st is None:
            return {}, set()
        with self._marks_lock:
            return {k: dict(v) for k, v in st.flags.items()}, set(st.skip)

    # ---------- KPI ----------
    def _count(self, eq: str, w: Wafer, res: WaferResult, injected) -> bool | None:
        """KPI 카운터(웨이퍼 단위 + 건 단위)를 올리고 웨이퍼 정답(True 이상 · False 정상 · None 모름)을 돌려준다."""
        k = self.k
        k.judged += 1
        alarm = res.alarm is not None
        k.alarms += alarm
        if injected is None:
            k.unknown += 1
            return None
        hits, unsure = self._match(eq, w, injected)
        if hits:
            k.abnormal += 1
            for inj in hits:  # 건 단위: 이 웨이퍼는 그 건의 judged번째 판정 웨이퍼
                inj.judged += 1
                if alarm and inj.detect_at is None:
                    inj.detect_at = inj.judged
            return True
        if unsure:
            k.unknown += 1
            return None
        k.normal += 1
        k.false_alarms += alarm
        return False

    def _match(self, eq: str, w: Wafer, injected: list[dict]) -> tuple[list[Injection], bool]:
        """이 웨이퍼를 '이상'으로 만드는 주입 건 목록과 '정답 모름' 여부. 주입 이력(_track) 기준 — 해제된 건도 본다.
        이력이 비어 있으면(_track을 거치지 않은 단위 시험) 넘겨받은 injected를 '지금 켜짐'으로 본다."""
        if not self.injections and injected:
            self._track(injected, w.first_ts if isinstance(w.first_ts, datetime) else datetime.now(timezone.utc))
        t0 = w.first_ts if isinstance(w.first_ts, datetime) else None
        hits, unsure = [], False
        for inj in self.injections.values():
            if inj.equipment_id != eq or inj.kind.startswith("path:"):
                continue
            if inj.since is not None and t0 is not None and t0 < inj.since:
                continue
            if inj.off is not None and t0 is not None:
                if t0 >= inj.off + timedelta(seconds=CLEAR_TAIL_S):
                    continue  # 해제 뒤(꼬리 지나서) 시작한 웨이퍼 — 이 주입과 무관
                if t0 > inj.last_on:
                    unsure = True  # 해제 시각 근처·EWMA 꼬리 — 정답 모름
                    continue
            if inj.kind in SINGLE_WAFER_KINDS:
                key = (eq, inj.since_raw)
                if key in self._single_used:
                    continue
                self._single_used.add(key)
            hits.append(inj)
        return hits, unsure

    def _truth(self, eq: str, w: Wafer, injected: list[dict]) -> bool | None:
        """웨이퍼 정답: True 이상, False 정상, None 모름(해제 시각 근처·EWMA 꼬리)."""
        hits, unsure = self._match(eq, w, injected)
        if hits:
            return True
        return None if unsure else False

    def _events(self) -> tuple[int, int, float | None]:
        """(셀 수 있는 주입 건, 그중 탐지된 건, 탐지 지연 웨이퍼 수 중앙값) — W1-P3-06 R."""
        done = [inj for inj in self.injections.values()
                if not inj.kind.startswith("path:") and inj.judged > 0 and self._decidable(inj)]
        delays = sorted(inj.detect_at for inj in done if inj.detect_at is not None)
        n = len(delays)
        p50 = None if n == 0 else (delays[n // 2] if n % 2 else (delays[n // 2 - 1] + delays[n // 2]) / 2)
        return len(done), n, p50

    def _decidable(self, inj: Injection) -> bool:
        """판정 웨이퍼가 있는 건 중 지금 셀 수 있는 것: 탐지됐거나, 해제돼 끝났거나, 탐지 기한(판정 웨이퍼 수)이 지난 것."""
        need = 1 if inj.kind in SINGLE_WAFER_KINDS else self.s.kpi_event_wafers
        return inj.detect_at is not None or inj.off is not None or inj.judged >= need

    def kpi(self) -> dict:
        """fp_rate(웨이퍼 단위) = 정답 '정상'인데 알람 / 정답을 아는 판정 웨이퍼(정상 + 이상).
        detection_rate(건 단위, 0.3.0) = 알람이 난 주입 건 / 셀 수 있는 주입 건. detect_delay_wafers_p50 = 탐지 지연 중앙값."""
        k = self.k
        known = k.normal + k.abnormal
        events, detected, p50 = self._events()
        return {"fp_rate": round(k.false_alarms / known, 4) if known else None,
                "detection_rate": round(detected / events, 4) if events else None,
                "injected_events": events, "detected_events": detected, "detect_delay_wafers_p50": p50,
                "judged_wafers": k.judged, "alarm_wafers": k.alarms, "unknown_truth_wafers": k.unknown,
                "baseline": self.baseline_status(),  # 재시작 직후 '판정 웨이퍼 0매'가 '정상'으로 보이지 않게
                        "source": "judge_loop", "since": None if self.started_at is None else self.started_at.isoformat()}

    def _fetch_live_state(self):
        if not self.s.live_url:
            return None
        try:
            with urllib.request.urlopen(f"{self.s.live_url}/demo/state", timeout=1.0) as r:  # noqa: S310 (설정 주소만)
                return list(json.loads(r.read().decode("utf-8")).get("injected") or [])
        except (OSError, ValueError) as e:
            log.debug("fmc-live 상태를 못 읽음", extra={"error": str(e)})
            return None

    # ---------- 스레드 ----------
    def start(self) -> None:
        self.started_at = datetime.now(timezone.utc)
        self.svc.loop_active = True  # 판정 창 전체 다시 읽기(path_store 다시 맞춤)는 루프 스레드만
        self._thread = threading.Thread(target=self._run, name="fmc-judge-loop", daemon=True)
        self._thread.start()
        log.info("판정 루프 시작", extra={"run_id": self.run_id, "period_s": self.s.judge_period_s})

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick(datetime.now(timezone.utc))
                self.last_error = None
            except Exception as e:  # DB 끊김 등 — 다음 주기에 다시
                self.last_error = f"{type(e).__name__}: {e}"
                log.warning("판정 루프 주기 실패", extra={"error": self.last_error})
            self._stop.wait(self.s.judge_period_s)

    def stop(self) -> None:
        self._stop.set()
        self.svc.loop_active = False
        if self._thread:
            self._thread.join(timeout=5)


def _baseline_dict(ready: bool, got: int, need: int) -> dict:
    return {"state": "ready" if ready else "learning", "wafers": got, "need": need,
            "note": None if ready else f"기준선 학습 중 ({got}/{need}매)"}


def _since(i: dict) -> datetime | None:
    v = i.get("since")
    if not v:
        return None
    try:
        return parse_ts(str(v)) if isinstance(v, str) else None
    except ValueError:
        return None
