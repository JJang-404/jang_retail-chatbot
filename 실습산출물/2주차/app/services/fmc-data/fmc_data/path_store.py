"""경로 판정 입력을 메모리에 들고 새 행만 읽는다 — W1-P3-06 K(폴링 성능).

왜: 조회 API·판정 루프가 부를 때마다 ``PgRepo.path_input``이 설비마다 판정 창(FMC_JUDGE_WINDOW_S, 1시간) 전체의
    heartbeat 행·trace 적재 시각(DISTINCT ingested_ts)·창 앞 요약을 다시 읽었다(설비 8대 × 약 0.1초 + 겹침 → 화면 폴링 2초,
    J 검증에서 같은 조회가 45개 겹쳐 PostgreSQL OOM).
어떻게: 실행(run_id)마다 아래를 메모리에 두고, 다음 호출에는 적재 시각이 (마지막으로 본 적재 시각 − OVERLAP_S)보다 뒤인
    행만 읽는다(인덱스 hb_run_ingest·trace_run_ingest 범위 — V2__indexes.sql). 같은 행을 두 번 읽어도 결과가 같게 집합으로 둔다
    (HopSeries.at은 최대값만 보므로 중복은 판정에 영향이 없다).
      · topo: (설비, 구간) → max(hb_kind)·max(hop_kind) — PgRepo.path_input의 구간 목록 조회와 같은 뜻(실행 전체의 최대)
      · rows: 접은 시각(fold_at) 뒤 heartbeat 관측 (적재, 수신, 기대 주기, 발생 시각 — 늦게 도착 판정용, 2026-11-28)
      · folded: fold_at 이전 행의 구간별 (max 적재, max 수신, max 기대 주기, None) — path_input의 '창 시작 전 요약 1행'과 같은 값
      · stage·stage_folded: trace 적재 시각(Bronze 단계 생존)과 fold_at 이전 최대
    build()는 path_input(run, eq, start, as_of)과 같은 PathInput을 메모리에서 만든다(tests/test_path_store.py가 같음을 확인).
    start < fold_at이면(이미 접은 구간이 필요) None 대신 NEED_DB를 돌려 호출자가 DB 경로(path_input)로 간다.
한계(검증 문서 §4):
  · 적재 시각이 (마지막으로 본 적재 시각 − 30초)보다 앞인 행이 늦게 커밋되면 다음 '다시 맞춤'(FMC_PATH_RESYNC_S, 기본 600초)까지
    빠진다. fmc-live는 적재 시각을 쓰기 직전에 정하고 한 연결로 차례로 커밋하므로(백필도 마지막 수신 뒤부터) 생기지 않는다.
  · fmc-live 보존 삭제(60분)로 DB에서 지워진 행도 메모리에는 판정 창 밖으로 접힐 때까지 남는다 — 판정 창(3,600 + 5초)
    밖 1시간 넘게 조용한 구간의 '마지막 수신'만 다를 수 있다(DB 경로는 null, 메모리는 마지막 값).
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta

from .path_engine import HopSeries, PathInput
from .repo import hop_kind_of

OVERLAP_S = 30.0  # 늦게 커밋되는 행을 위해 다시 읽는 겹침(초)
FOLD_MARGIN_S = 300.0  # 판정 창보다 이만큼 더 오래된 행만 요약으로 접는다
NEED_DB = object()  # build(): 메모리로는 못 만듦(이미 접은 구간이 필요) → DB 경로


def _mx(a, b):
    return b if a is None else a if b is None else max(a, b)


def _mx3(a: tuple | None, b: tuple) -> tuple:
    """요약 행 — 열마다 최대, 발생 시각은 None(요약은 수신 지연을 세지 않는다)."""
    return (b[0], b[1], b[2], None) if a is None else (max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]), None)


class RunPathStore:
    """실행 하나의 경로 판정 입력. 스레드 안전(refresh·build는 같은 잠금)."""

    def __init__(self, repo, run_id: str, keep_s: float, resync_s: float = 600.0, mono=time.monotonic):
        self.repo, self.run_id = repo, run_id
        self.keep_s, self.resync_s, self._mono = keep_s, resync_s, mono
        self.lock = threading.RLock()
        self.synced_at: float | None = None
        self.syncs = self.refreshes = 0
        self._reset()

    def _reset(self) -> None:
        self.topo: dict[str, dict[str, list]] = {}
        self.rows: dict[str, dict[str, set]] = {}
        self.folded: dict[str, dict[str, tuple]] = {}
        self.stage: dict[str, set] = {}
        self.stage_folded: dict[str, datetime] = {}
        self.fold_at: datetime | None = None
        self.hb_hwm: datetime | None = None
        self.st_hwm: datetime | None = None

    # ---------- 읽기 ----------
    def _add_hb(self, rows) -> None:
        for eq, hop, ing, rcv, exp, hb_kind, hop_kind, *evt in rows:  # evt = [발생 시각](repo.hb_rows 8번째 열)
            t = self.topo.setdefault(eq, {}).setdefault(hop, [None, None])
            t[0], t[1] = _mx(t[0], hb_kind), _mx(t[1], hop_kind)
            self.rows.setdefault(eq, {}).setdefault(hop, set()).add((ing, rcv, float(exp), evt[0] if evt else None))
            self.hb_hwm = _mx(self.hb_hwm, ing)

    def _add_stage(self, rows) -> None:
        for eq, ing in rows:
            self.stage.setdefault(eq, set()).add(ing)
            self.st_hwm = _mx(self.st_hwm, ing)

    def sync(self, as_of: datetime) -> None:
        """처음·다시 맞춤: 접는 시각 이전은 요약 1행씩, 그 뒤는 행 그대로(as_of 뒤 행도 — 구간 목록은 실행 전체 기준)."""
        cut = as_of - timedelta(seconds=self.keep_s)
        self._reset()
        for eq, hop, ing, rcv, exp, hb_kind, hop_kind in self.repo.hb_summary(self.run_id, cut):
            t = self.topo.setdefault(eq, {}).setdefault(hop, [None, None])
            t[0], t[1] = _mx(t[0], hb_kind), _mx(t[1], hop_kind)
            if ing is not None:
                self.folded.setdefault(eq, {})[hop] = (ing, rcv, float(exp), None)
        for eq, ing in self.repo.stage_summary(self.run_id, cut):
            if ing is not None:
                self.stage_folded[eq] = ing
        self.fold_at = cut
        self._add_hb(self.repo.hb_rows(self.run_id, cut))
        self._add_stage(self.repo.stage_rows(self.run_id, cut))
        self.synced_at = self._mono()
        self.syncs += 1

    def _after(self, hwm: datetime | None) -> datetime:
        if hwm is None:
            return self.fold_at
        return max(self.fold_at, hwm - timedelta(seconds=OVERLAP_S))

    def refresh(self, as_of: datetime, allow_resync: bool = True) -> None:
        with self.lock:
            due = self.synced_at is None or (allow_resync and self.resync_s > 0
                                             and self._mono() - self.synced_at >= self.resync_s)
            if due:
                self.sync(as_of)
            else:
                self._add_hb(self.repo.hb_rows(self.run_id, self._after(self.hb_hwm)))
                self._add_stage(self.repo.stage_rows(self.run_id, self._after(self.st_hwm)))
                self.refreshes += 1
            self._fold(as_of - timedelta(seconds=self.keep_s))

    def _fold(self, cut: datetime) -> None:
        """cut 이전 행을 요약으로 접는다(메모리가 판정 창 크기만큼만). cut은 뒤로 가지 않는다."""
        if self.fold_at is not None and cut <= self.fold_at:
            return
        for eq, hops in self.rows.items():
            for hop, rs in hops.items():
                old = [r for r in rs if r[0] <= cut]
                if old:
                    rs.difference_update(old)
                    f = self.folded.setdefault(eq, {})
                    acc = f.get(hop)
                    for r in old:
                        acc = _mx3(acc, r)
                    f[hop] = acc
        for eq, st in self.stage.items():
            old = [x for x in st if x <= cut]
            if old:
                st.difference_update(old)
                self.stage_folded[eq] = _mx(self.stage_folded.get(eq), max(old))
        self.fold_at = cut

    # ---------- 판정 입력 ----------
    def equipment_ids(self) -> list[str]:
        with self.lock:
            return sorted(self.topo)

    def build(self, eq: str, start: datetime, as_of: datetime, anchor: datetime | None):
        """PgRepo.path_input(run, eq, start, as_of)와 같은 PathInput. 설비 없음 → None, 접은 구간 필요 → NEED_DB."""
        with self.lock:
            topo = self.topo.get(eq)
            if topo is None:
                return None
            if self.fold_at is None or start < self.fold_at:
                return NEED_DB
            lim = min(start, as_of)
            hops = []
            for hop in sorted(topo):
                rs = self.rows.get(eq, {}).get(hop, ())
                series = [r for r in rs if start < r[0] <= as_of]
                summ = self.folded.get(eq, {}).get(hop)
                for r in rs:
                    if r[0] <= lim:
                        summ = _mx3(summ, r)
                if summ is not None:
                    series.append(summ)
                hb_kind, hop_kind = topo[hop]
                hops.append(HopSeries(hop, hop_kind_of(hb_kind, hop_kind), series))
            st = self.stage.get(eq, ())
            stage = {x for x in st if start < x <= as_of}
            m = self.stage_folded.get(eq)
            for x in st:
                if x <= lim:
                    m = _mx(m, x)
            if m is not None:
                stage.add(m)
            return PathInput(eq, hops, sorted(stage), anchor or start)

    def stats(self) -> dict:
        with self.lock:
            return {"syncs": self.syncs, "refreshes": self.refreshes,
                    "hb_rows": sum(len(r) for h in self.rows.values() for r in h.values()),
                    "stage_rows": sum(len(s) for s in self.stage.values())}
