"""조회 유스케이스 — 계약 P3_설계/api/fmc-data.yaml 응답 모양을 만든다. 모든 응답은 가상 데이터라 simulated=true(FMC-F007-AC3).

W1-P3-06 K(폴링 성능): 경로 판정은 실행마다 스냅숏 하나(``path_snapshot``)를 판정 루프와 조회 API가 같이 쓴다.
  · 입력은 path_store(메모리 + 새 행만 읽기), 판정 규칙·순서는 path_engine.judge_path 그대로.
  · 스냅숏은 FMC_SNAPSHOT_TTL_S(기본 5초) 동안 재사용한다(판정 시각 차와 만든 뒤 경과가 모두 TTL 이내).
    판정 루프가 켜져 있으면 주기(5초)마다 새로 만들어 게시하므로 조회는 대개 루프 결과를 그대로 쓴다.
  · 같은 실행을 동시에 여러 요청이 부르면 잠금 하나로 한 번만 계산하고 나머지는 그 결과를 쓴다(요청 합치기).
  · 적재 Job(loader)·과거 시각 판정은 예전처럼 DB 경로(``path_result``)를 쓴다.
W1-P3-06 Q(계약 0.3.0, 동시 다발 이상): 경로 응답에 ``faults``(자기 상태가 지연·끊김인 구간 전부, 경로 순서 — 원인 구간 하나만이
  아니라, 상류 끊김에 가린 구간도 '확인 불가'로 표시해 남김), 값 판정에 ``anomalies``(센서 계통마다, value_judge).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from .alerts import decode_alert
from .config import Settings
from .judge import DELAYED, DOWN, UNKNOWN, Rules
from .path_engine import PathResult, judge_path, worst_state
from .path_store import NEED_DB, FOLD_MARGIN_S, RunPathStore
from .repo import Repo
from .value_judge import judgement as value_judgement


class NotFound(Exception):
    pass


def iso(t: datetime | None) -> str | None:
    if t is None:
        return None
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def hms(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%H:%M:%S")


def tz_name(offset_h: float) -> str:
    """화면 표기 시간대 이름 — 9 → 'KST', 0 → 'UTC', 그 밖 'UTC+5.5'처럼."""
    if offset_h == 9:
        return "KST"
    if offset_h == 0:
        return "UTC"
    return f"UTC{offset_h:+g}"


def local_hms(t: datetime, offset_h: float) -> str:
    """현장 시각(FMC_TZ_OFFSET_H, 기본 KST) hh:mm:ss — 진단 문장은 화면과 같은 시간대로 쓴다(W1-P3-06 O)."""
    return (t.astimezone(timezone.utc) + timedelta(hours=offset_h)).strftime("%H:%M:%S")


Clock = Callable[[str], datetime]  # run_id → 판정 시각
UPSTREAM_NOTE = "확인 불가(상류 끊김)"  # 원인 구간보다 설비 쪽 구간 — 신호가 원인 구간을 지나 오므로 같이 조용하다(시제품 E)
UPSTREAM_NOTE_DELAY = "확인 불가(상류 지연)"  # 원인 구간이 지연이면 설비 쪽 신호도 같이 늦다 — 끊김이 아니므로 문구를 나눈다(2026-11-28)


def upstream_note(r: "PathResult") -> str:
    """가려진 구간 문구 — 원인 구간이 끊김이면 '상류 끊김', 지연이면 '상류 지연'."""
    return UPSTREAM_NOTE if r.diagnosis.state == DOWN else UPSTREAM_NOTE_DELAY


@dataclass
class PathSnapshot:
    """실행 하나의 판정 시각 t 경로 판정 결과(설비 → PathResult). 판정 루프·조회 API 공용."""

    run_id: str
    t: datetime
    results: dict[str, PathResult]
    made: float  # time.monotonic()

    @property
    def equipment_ids(self) -> list[str]:
        return sorted(self.results)


def fresh_enough(t_made: datetime, made: float, t: datetime, ttl: float) -> bool:
    """판정 시각 차(|t − t_made|)와 만든 뒤 경과가 모두 ttl 이내면 재사용. ttl ≤ 0이면 늘 새로."""
    return ttl > 0 and abs((t - t_made).total_seconds()) <= ttl and time.monotonic() - made <= ttl


class FmcData:
    def __init__(self, repo: Repo, settings: Settings, clock: Clock | None = None):
        self.repo, self.s = repo, settings
        self.rules = Rules(settings.delayed_x, settings.down_x, settings.recover_k)
        self._clock = clock
        self._stores: dict[str, RunPathStore] = {}
        self._snaps: dict[str, PathSnapshot] = {}
        self._run_locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self.snap_builds = 0  # 시험·측정용: 스냅숏을 실제로 계산한 횟수
        self.loop_active = False  # 판정 루프가 돌면 True — 조회 요청은 '다시 맞춤'(창 전체 읽기)을 루프에 맡긴다

    # ---- 공통 ----
    def run_id(self, run_id: str | None) -> str | None:
        return run_id or self.s.default_run_id or self.repo.latest_run_id()

    def now(self, run_id: str) -> datetime:
        if self._clock:
            return self._clock(run_id)
        if self.s.clock == "data":
            return self.repo.max_ingested(run_id) or datetime.now(timezone.utc)
        return datetime.now(timezone.utc)

    # ---- 경로 상태(F001) ----
    def path_result(self, run_id: str, equipment_id: str, as_of: datetime) -> PathResult | None:
        """DB 경로(캐시 없음) — 적재 Job·과거 시각 판정·메모리로 못 만들 때."""
        start = as_of - timedelta(seconds=self.s.judge_window_s + self.s.step_s)
        inp = self.repo.path_input(run_id, equipment_id, start, as_of)
        if inp is None:
            return None
        return self._judge(inp, as_of)

    def _judge(self, inp, as_of: datetime) -> PathResult:
        return judge_path(inp, as_of, self.rules, self.s.step_s, self.s.judge_window_s, self.s.stage_hop or None,
                          self.s.latency_n, self.s.latency_x, self.s.latency_baseline)

    def _lock(self, run_id: str) -> threading.Lock:
        with self._guard:
            return self._run_locks.setdefault(run_id, threading.Lock())

    def _store(self, run_id: str) -> RunPathStore:
        st = self._stores.get(run_id)
        if st is None:
            keep = self.s.judge_window_s + self.s.step_s + FOLD_MARGIN_S
            st = self._stores[run_id] = RunPathStore(self.repo, run_id, keep, self.s.path_resync_s)
        return st

    def path_snapshot(self, run_id: str, t: datetime | None = None, *, fresh: bool = False,
                      publish: bool = True) -> PathSnapshot:
        """판정 시각 t(없으면 지금)의 설비별 경로 판정. fresh=False면 TTL 안 스냅숏을 재사용(요청 합치기).
        판정 루프는 fresh=True로 새로 만들고, 값 판정까지 끝낸 뒤 publish_snapshot으로 게시한다."""
        t = t or self.now(run_id)
        ttl = self.s.snapshot_ttl_s
        if not fresh:
            snap = self._snaps.get(run_id)
            if snap is not None and fresh_enough(snap.t, snap.made, t, ttl):
                return snap
        with self._lock(run_id):
            if not fresh:  # 기다리는 동안 다른 요청·루프가 만들었으면 그것을 쓴다
                snap = self._snaps.get(run_id)
                if snap is not None and fresh_enough(snap.t, snap.made, t, ttl):
                    return snap
            snap = self._build_snapshot(run_id, t)
            if publish:
                self.publish_snapshot(snap)
            return snap

    def publish_snapshot(self, snap: PathSnapshot) -> None:
        cur = self._snaps.get(snap.run_id)
        if cur is None or snap.t >= cur.t:
            self._snaps[snap.run_id] = snap

    def _build_snapshot(self, run_id: str, t: datetime) -> PathSnapshot:
        store = self._store(run_id)
        store.refresh(t, allow_resync=not self.loop_active or threading.current_thread().name == "fmc-judge-loop")
        anchor = self.repo.run_anchor(run_id)  # 인덱스 min 1회(보존 삭제로 바뀌므로 스냅숏마다 읽음 — 약 1 ms)
        start = t - timedelta(seconds=self.s.judge_window_s + self.s.step_s)
        results: dict[str, PathResult] = {}
        for eq in store.equipment_ids():
            inp = store.build(eq, start, t, anchor)
            if inp is NEED_DB:
                inp = self.repo.path_input(run_id, eq, start, t)
            if inp is None:
                continue
            results[eq] = self._judge(inp, t)
        self.snap_builds += 1
        return PathSnapshot(run_id, t, results, time.monotonic())

    @classmethod
    def diagnosis_dict(cls, r: PathResult, tz_offset_h: float = 9.0) -> dict:
        """원인 판정(judge.diagnose, 트레이서 정본 그대로) → 화면 문장. W1-P3-06 O에서 표시만 두 가지 고침:
        ① 마지막 수신 시각 = 현장 시각(FMC_TZ_OFFSET_H, 기본 KST) — 화면의 다른 시각과 같은 시간대.
        ② 표시 상태 올림: 원인 구간 자체는 '지연'(자기 주기 × 5 전)인데, 그 구간을 지나 오는 설비 쪽 구간(확인 불가로 가린 구간)이
           이미 '끊김'이면 상태·문장을 '끊김 의심'으로 올린다. 장비 행(worst_state = down)과 문장이 어긋나지 않게.
           예: LINK 끊김 — 장비 heartbeat(5초)는 25초 뒤 down, 통신 linktest(10초)는 50초 뒤에야 down.
           판정 규칙·ops.alert 상태 전이는 그대로(정본 judge.py 불변) — 문서 W1-P3-06_O §2."""
        d = r.diagnosis
        state, msg = d.state, d.message
        hop = next((h for h in r.hops if h.hop_id == d.hop_id), None)
        if hop is not None:
            if d.state == DELAYED and hop.by_latency and hop.latency_s is not None:  # 늦게 도착(2026-11-28)
                msg = f"{msg}(늦게 도착 — 수신 지연 {hop.latency_s:.0f}초, 기대 주기 {hop.expected_s:g}초)"
            elif d.state == DELAYED:
                masked = cls.masked_hops(r)
                silent = [h for h in r.hops if h.hop_id in masked and h.state == DOWN]
                if silent:
                    state = DOWN
                    gap = max((h.gap_s or 0.0) for h in silent)
                    msg = (f"{d.equipment_id}의 {hop.hop_id}({hop.label}) 구간 끊김 의심"
                           f"(이 구간을 지나 오는 장비 신호 {gap:.0f}초 없음)")
            seen = (f"마지막 수신 {local_hms(hop.last_seen, tz_offset_h)}({tz_name(tz_offset_h)})"
                    if hop.last_seen else "수신 기록 없음")
            msg = f"{msg}. {seen}. {hop.owner} 확인 필요."
        out = {"hop_id": d.hop_id, "state": state, "message": msg}
        if r.owner:
            out["owner"] = r.owner
        return out

    @staticmethod
    def masked_hops(r: PathResult) -> set[str]:
        """원인 구간(수집기까지)보다 설비 쪽에서 지연·끊김으로 보이는 구간 — 그 신호는 원인 구간을 지나 오므로 판단할 수 없다.
        표시만 unknown('확인 불가(상류 끊김)')으로 바꾼다. 판정·원인 지목·알람·worst_state는 그대로(시제품 E app.js와 같은 표시)."""
        d = r.diagnosis
        order = [h.hop_id for h in r.hops]
        if d.hop_id not in order or d.state not in (DELAYED, DOWN):
            return set()
        kinds = [h.hop_kind for h in r.hops]
        ci = kinds.index("collector") if "collector" in kinds else len(order) - 1
        k = order.index(d.hop_id)
        if k > ci:  # 수집기 뒤 단계가 원인이면 앞 구간은 관측 가능
            return set()
        return {h.hop_id for h in r.hops[:k] if h.state in (DELAYED, DOWN)}

    @classmethod
    def faults_list(cls, r: PathResult, delayed_x: float) -> list[dict]:
        """0.3.0 PathFault — 자기 상태(판정 원본)가 지연·끊김인 구간 전부, 경로 순서. 상류 끊김에 가린 구간도 빼지 않고
        hops_list와 같은 표시(state=unknown, note='확인 불가(상류 끊김)')로 남긴다. cause = 원인 구간(diagnosis.hop_id).
        since = 그 구간이 ok에서 벗어난 시각 = 마지막 수신 + 지연 배수(FMC_DELAYED_X) × 기대 주기(judge.raw_state의 지연 경계).
        늦게 도착으로 지연인 구간(2026-11-28)은 마지막 수신이 최근이라 그 식이 미래가 되므로, 지연으로 바뀐 판정 주기(bad_since)를 쓴다.
        latency_s = 최근 수신 지연 중앙값(계약 0.3.0, 모르면 null).
        수신 기록 없음(unknown)·신호 대기(pending)는 이상 구간으로 세지 않는다. Bronze 단계(stage)는 계약 hop_kind 열거값에 없어
        hops처럼 뺀다(원인·worst_state에는 그대로 쓴다)."""
        masked = cls.masked_hops(r)
        out = []
        for h in r.hops:
            if h.hop_kind == "stage" or h.state not in (DELAYED, DOWN):
                continue
            if h.by_latency:
                since = h.bad_since
            else:
                since = (h.last_seen + timedelta(seconds=delayed_x * h.expected_s)
                         if h.last_seen is not None and h.expected_s else None)
            out.append({"hop_id": h.hop_id, "hop_kind": h.hop_kind, "label": h.label,
                        "state": UNKNOWN if h.hop_id in masked else h.state, "since": iso(since),
                        "gap_s": h.gap_s, "latency_s": h.latency_s, "expected_s": h.expected_s, "owner": h.owner,
                        "cause": h.hop_id == r.diagnosis.hop_id,
                        "note": upstream_note(r) if h.hop_id in masked else None})
        return out

    @classmethod
    def hops_list(cls, r: PathResult) -> list[dict]:
        # 계약 hop_kind 열거값(equipment·link·collector·sensor_controller)에 '수집기 뒤 단계'가 없어 Bronze 단계는 hops에서 뺀다.
        # 판정·원인 지목(diagnosis)에는 그대로 쓴다 — 갭·제안은 검증 문서 참고.
        masked = cls.masked_hops(r)
        return [{"hop_id": h.hop_id, "hop_kind": h.hop_kind, "label": h.label,
                 "state": UNKNOWN if h.hop_id in masked else h.state,
                 "note": upstream_note(r) if h.hop_id in masked else None,
                 "last_seen": iso(h.last_seen), "gap_s": h.gap_s, "latency_s": h.latency_s,
                 "expected_s": h.expected_s or 0.0, "owner": h.owner}
                for h in r.hops if h.hop_kind != "stage"]

    def path_status(self, equipment_id: str, run_id: str | None, as_of: datetime | None = None) -> dict:
        rid = self.run_id(run_id)
        if rid is None:
            raise NotFound(f"적재된 실행 없음(run_id={run_id})")
        if as_of is None:  # 지금 — 판정 루프·화면과 같은 스냅숏
            snap = self.path_snapshot(rid)
            t, r = snap.t, snap.results.get(equipment_id)
        else:
            t = as_of
            r = self.path_result(rid, equipment_id, t)
        if r is None:
            raise NotFound(f"설비 {equipment_id} 없음(run_id={rid})")
        return {"equipment_id": equipment_id, "as_of": iso(t), "run_id": rid, "hops": self.hops_list(r),
                "diagnosis": self.diagnosis_dict(r, self.s.tz_offset_h),
                "faults": self.faults_list(r, self.s.delayed_x), "simulated": True}

    def list_equipment(self, run_id: str | None) -> dict:
        rid = self.run_id(run_id)
        if rid is None:
            return {"as_of": iso(datetime.now(timezone.utc)), "items": [], "simulated": True}
        t = self.now(rid)
        items = []
        for eq in self.repo.equipment_ids(rid):
            r = self.path_result(rid, eq, t)
            if r is None:
                continue
            v = self._judgement(rid, eq, t)
            items.append({"equipment_id": eq, "worst_state": worst_state(r.hops), "diagnosis": self.diagnosis_dict(r, self.s.tz_offset_h),
                          "value_alarm": bool(v["alarm"])})
        return {"as_of": iso(t), "run_id": rid, "items": items, "simulated": True}

    # ---- 값 판정(F002) ----
    def _judgement(self, rid: str, equipment_id: str, t: datetime) -> dict:
        rows = self.repo.value_rows(rid, equipment_id, self.s.value_step, t)
        return value_judgement(equipment_id, rows, self.s.baseline_wafers, self.s.run_rule_n or None,
                               self.s.value_min_samples, self.s.recover_k)

    def judgement(self, equipment_id: str, run_id: str | None) -> dict:
        rid = self.run_id(run_id)
        if rid is None or not self.repo.has_equipment(rid, equipment_id):
            raise NotFound(f"설비 {equipment_id} 없음(run_id={rid})")
        t = self.now(rid)
        out = self._judgement(rid, equipment_id, t)
        return {**out, "as_of": iso(t), "run_id": rid, "simulated": True}

    # ---- 알람 ----
    def alerts(self, equipment_id: str | None, since: datetime | None, until: datetime | None, limit: int,
               run_id: str | None) -> dict:
        rid = self.run_id(run_id)
        if rid is None:
            return {"items": [], "simulated": True}
        rows = self.repo.alerts(rid, equipment_id, since, until, limit)
        # W1-P3-06: 값 이상 행(hop_id=VALUE)은 message JSON을 풀어 kind=value·value_anomaly(7항목)로 돌려준다
        return {"run_id": rid, "items": [decode_alert({**r, "at_ts": iso(r["at_ts"])}) for r in rows], "simulated": True}

    # ---- 수집 로그(0.3.0, W1-P3-06 T) ----
    def logs(self, equipment_id: str | None, source: str | None, level: str | None, q: str | None, limit: int,
             run_id: str | None) -> dict:
        rid = self.run_id(run_id)
        if rid is None:
            return {"items": [], "truncated": False, "simulated": True}
        rows = self.repo.logs(rid, equipment_id, source, level, q or None, limit)  # limit+1행까지 — 넘치면 truncated
        items = [{**r, "ts": iso(r["ts"])} for r in rows[:limit]]
        return {"run_id": rid, "items": items, "truncated": len(rows) > limit, "simulated": True}
