"""모니터링 재설계 조회(W1-P3-06 §3-1) — 라인 현황·장비 8대·센서 목록·추세(기준선 ±3σ)·웨이퍼 trace(전처리/원본)·TTTM·전처리 설정.

정본 AC: FMC-F008-AC3(정상이면 8대 전부, 색 0건 — 상태 값 normal)·AC4(최근 50매 추세 + 기준선 평균·±3σ + 정상 구간)
        FMC-F010-AC3(전처리 설정을 바꾸면 같은 원본으로 다시 계산 — 결과를 캐시하지 않고 요청마다 계산, 기준선 캐시는 설정 키별)
        FMC-F010-AC4(원본 보기: 전처리 전 값 + 제외·보정 점과 사유).

추세 기준선(계약 baseline):
  · 그 실행에서 그 장비·센서의 **처음 정상 웨이퍼 FMC_TREND_BASELINE_WAFERS매**(기본 25 = 판정 루프 기준선 매수)의
    웨이퍼 요약값으로 배운다. 정상 = 판정 루프가 알람 내지 않았고 주입 정답이 이상·모름이 아니며 튀지 않은 웨이퍼(W1-P3-06 O,
    _baseline). 루프가 이 센서로 알람 낸 웨이퍼는 아래 규칙에 안 걸려도 적색(rule = 루프 규칙 — 배너·행과 같은 판정). 판정 시각까지 그 절반(최소 3매)도 안 모였으면 baseline = null, flagged 전부 false.
  · 챔버가 세정 뒤 처리한 매수(wafers_since_clean)에 따라 값이 정상적으로 기운다(HTR_OUT +0.4 %/매 등, value_model slope).
    평평한 ±3σ 띠면 정상 운전 중에도 점이 띠 밖으로 나가 "처음부터 이상"이 다시 생긴다 → 기준선 웨이퍼에서
    세정 후 매수에 대한 기울기를 최소제곱으로 함께 배우고(서로 다른 매수 3개 이상·범위 4매 이상일 때만, 아니면 0),
    점마다 expected·ucl·lcl을 준다. baseline.mean·ucl·lcl은 기준선 웨이퍼 평균 매수(since_ref) 자리 값이다.
  · σ = 잔차 표준편차(자유도 n−2, 기울기를 안 쓰면 n−1).
  · W1-P3-06 E(실연동): 10매로 배운 기울기·σ는 실데이터에서 크게 틀렸다(EQP-01 HF_LOAD σ 0.098 ↔ 100매 잔차 0.19,
    HTR_OUT 기울기 0.33 ↔ 0.40) → 정상 8대인데 추세 점 수십 개가 이탈로 표시됐다. 그래서 전처리(pre)·평균(mean) 추세는
    판정 루프와 같은 value_model 사전값을 쓴다: 기울기 = 센서 정상 기울기(SV.slope), σ = max(학습 σ, 센서 공칭 σ).
  · flagged = 판정 루프 값 규칙과 같은 뜻만 적색: |z| ≥ 5(1매, rule 'sigma5_single') 또는 3매 연속 같은 쪽 |z| > 3
    (rule 'run3_sigma3'). ±3σ 띠 밖 1매는 띠로만 보이고 적색이 아니다(정상 50매 중 우연한 3σ 이탈 확률 약 13%).

폴링 성능(W1-P3-06 K): 라인 현황·장비 8대·장비 스냅숏은 FmcData.path_snapshot(판정 루프와 같은 스냅숏, TTL 5초) 하나에서
  만든 '화면 상태'(_view)를 같이 쓴다 — 스냅숏이 같으면 다시 계산하지 않는다. 최근 trace는 설비마다 인덱스 뒤에서 1행(LATERAL).
  TTTM은 (실행, SVID, 요약값, 전처리 설정 키)마다 TTL 동안 재사용 — 설정을 바꾸면 키가 달라져 바로 다시 계산(FMC-F010-AC3).

동시 다발 이상(W1-P3-06 Q, 계약 0.3.0): 장비 한 대에 값 이상(센서 계통마다)·경로 이상(구간마다)이 여러 개 있어도 모두 낸다.
  · 값 이상 계통: 판정 루프가 켜져 있으면 ops.alert의 (설비, 계통)별 마지막 VALUE 전이가 상태 정본(alerts.value_states),
    상세(최근 알람 웨이퍼 값·영향 웨이퍼)는 루프 메모리(JudgeLoop.value_anomalies), 없으면 그 전이 행의 7항목.
    루프가 꺼져 있으면 value_judge.judgement의 anomalies(같은 계통별 규칙·복귀).
  · 장비 행: state는 하나(가장 심한 것: down > delayed > anomaly), states[]는 함께 있는 상태 전부, value_anomalies[](짧은 형식,
    |z| 큰 것부터), path_faults[](service.faults_list, 경로 순서). 라인 현황 faults_total = 장비 전체 계통 수 + 구간 수.
  · 장비 스냅숏: 이상인 모든 계통의 알람 센서를 anomaly로.
  · /judgement(루프 켜짐): anomalies와 단일 필드(맨 앞)를 장비 행과 같은 루프 결과로 맞춘다(Monitor.judgement).
"""

from __future__ import annotations

import json
import logging
import math
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .alerts import VALUE_ANOMALY, value_states
from .judge import DELAYED, DOWN
from .path_engine import worst_state
from .preprocess import (
    EXCLUDED, FILLED, KEPT, SUMMARY_STATS, ConfigError, PreprocessConfig, RawPoint, mark, raw_summary, series, summarize,
)
from .service import FmcData, NotFound, PathSnapshot, fresh_enough, iso
from .value_judge import anomaly_severity, screen_values
from .value_model import CLASSES, SV, expected

log = logging.getLogger("fmc_data.monitor")
MODES = ("pre", "raw")
SIGMA_K = 3.0
SNAPSHOT_WINDOW_S = 120.0  # 장비 스냅숏: 센서별 최근 표본을 찾는 수신 시각 창(초)
TTTM_K = 3.0  # 매칭 점검: 나머지 장비 평균에서 장비 안 σ의 이 배수 이상(장비 간 정상 차이는 설계상 0.7σ — 3σ면 약 4배)
TTTM_MIN_WAFERS = 10  # 매칭 점검을 낼 최소 웨이퍼 수(장비당)
TTTM_MIN_EQ = 3  # 비교 장비 최소 대수(자기 포함)
MISSING_S = 30.0  # 장비 스냅숏: 마지막 표본이 이보다 오래면 missing(웨이퍼 2매 주기 — 히터 0.2 Hz도 5초마다 온다)


class PreprocessStore:
    """전처리 설정 1벌(서비스 전체 공용). 메모리 + 선택 파일 저장(FMC_PREPROCESS_FILE)."""

    def __init__(self, path: str = ""):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._cfg = PreprocessConfig()
        self.updated_at: datetime | None = None
        if self.path and self.path.exists():
            try:
                self._cfg = PreprocessConfig.from_dict(json.loads(self.path.read_text(encoding="utf-8")))
            except (ValueError, OSError) as e:
                log.warning("전처리 설정 파일을 못 읽어 기본값 사용", extra={"error": str(e)})

    def get(self) -> PreprocessConfig:
        with self._lock:
            return self._cfg

    def put(self, body: dict) -> PreprocessConfig:
        cfg = PreprocessConfig.from_dict(body, PreprocessConfig())  # PUT = 전체 교체(빠진 항목은 기본값)
        with self._lock:
            self._cfg = cfg
            self.updated_at = datetime.now(timezone.utc)
            if self.path:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                except OSError as e:
                    log.warning("전처리 설정 파일 저장 실패(메모리에는 반영)", extra={"error": str(e)})
        return cfg

    def as_dict(self) -> dict:
        cfg = self.get()
        return {**cfg.to_dict(), "updated_at": iso(self.updated_at)}


def _r(v: float | None, nd: int = 6) -> float | None:
    return None if v is None else round(v, nd)


class Monitor:
    def __init__(self, svc: FmcData, store: PreprocessStore, loop=None):
        self.svc, self.repo, self.s = svc, svc.repo, svc.s
        self.store = store
        self.loop = loop  # JudgeLoop(있으면 KPI 카운터)
        self._base_cache: dict[tuple, dict | None] = {}
        self._lock = threading.Lock()
        self._views: dict[str, tuple[PathSnapshot, dict]] = {}  # run → (스냅숏, 화면 상태)
        self._eq_snaps: dict[tuple[str, str], tuple[PathSnapshot, dict]] = {}
        self._view_lock = threading.Lock()
        self._tttm: dict[tuple, tuple[datetime, float, dict]] = {}
        self._wv: dict[tuple, dict] = {}  # (실행, 설비, SVID, 설정 키, 모드, 요약값) → {(웨이퍼, 행 수, 마지막 시각): 값}
        self._wv_meta: dict[tuple, tuple] = {}  # 같은 키 → (센서 이름, 단위)
        self._wv_lock = threading.Lock()
        self._tttm_lock = threading.Lock()

    # ---------- 공통 ----------
    def _rid(self, run_id: str | None) -> str:
        rid = self.svc.run_id(run_id)
        if rid is None:
            raise NotFound(f"적재된 실행 없음(run_id={run_id})")
        return rid

    def _need_eq(self, rid: str, eq: str) -> None:
        if not self.repo.has_equipment(rid, eq):
            raise NotFound(f"설비 {eq} 없음(run_id={rid})")

    def _window(self, t: datetime) -> tuple[datetime, datetime]:
        return t - timedelta(seconds=self.s.trend_lookback_s), t

    # ---------- 장비 8대 · 라인 현황 ----------
    def _view(self, rid: str) -> tuple[PathSnapshot, dict]:
        """스냅숏 하나의 화면 상태 {items, judged, latest, alarm_svids, anomalies, alarms_today}. 스냅숏이 같으면 재사용(요청 합치기)."""
        snap = self.svc.path_snapshot(rid)
        cur = self._views.get(rid)
        if cur is not None and cur[0] is snap:
            return cur
        with self._view_lock:
            cur = self._views.get(rid)
            if cur is not None and cur[0] is snap:
                return cur
            items, judged, latest, svids, anoms = self.equipment_items(rid, snap.t, snap)
            view = {"items": items, "judged": judged, "latest": latest, "alarm_svids": svids, "anomalies": anoms,
                    "alarms_today": self.repo.count_alerts(rid, self.day_start(snap.t))}
            self._views[rid] = (snap, view)
            return snap, view

    def _loop_anomalies(self, rid: str) -> dict[str, list[dict]]:
        """판정 루프 켜짐: (설비, 계통)별 마지막 VALUE 전이가 anomaly인 계통 → ValueAnomaly 목록(|z| 큰 것부터).
        상세는 루프 메모리(같은 계통이 루프에서도 anomaly일 때), 없으면 전이 행의 7항목(since = 그 행 시각)."""
        out: dict[str, list[dict]] = {}
        for eq, per in value_states(self.repo.last_alert_states(rid)).items():
            live = {}
            if self.loop is not None and hasattr(self.loop, "value_anomalies"):
                live = {a["group"]: a for a in self.loop.value_anomalies(eq)}
            anoms = []
            for g, a in per.items():
                if a["to_state"] != VALUE_ANOMALY:
                    continue
                item = live.get(g)
                if item is None:
                    items = a["msg"].get("items")
                    if not items:
                        continue
                    item = {**items, "group": g, "since": iso(a["at_ts"]),
                            "affected_wafers": list(items.get("affected_wafers") or [items.get("wafer_id")])}
                anoms.append(item)
            anoms.sort(key=lambda x: -anomaly_severity(x))
            if anoms:
                out[eq] = anoms
        return out

    def equipment_items(self, rid: str, t: datetime, snap: PathSnapshot | None = None
                        ) -> tuple[list[dict], int, dict, dict, dict]:
        """설비별 표 행 + (루프 꺼짐일 때) 값 판정한 웨이퍼 수 합 + 설비별 최근 trace 행 + 값 이상 센서(svid 목록, 이상인 계통 전부)
        + 설비별 값 이상 계통(ValueAnomaly 목록)."""
        snap = snap or self.svc.path_snapshot(rid, t)
        eqs = snap.equipment_ids
        latest = self.repo.latest_trace(rid, t, t - timedelta(seconds=self.s.trend_lookback_s), eqs)
        # 판정 루프가 남긴 계통별 마지막 VALUE 전이(루프가 값 판정을 끝낸 뒤 스냅숏을 게시하므로 같은 주기 결과)
        anomalies: dict[str, list[dict]] = self._loop_anomalies(rid) if self.s.judge_loop else {}
        alarm_svids: dict[str, list[int]] = {}
        items, judged = [], 0
        for eq in eqs:
            r = snap.results.get(eq)
            if r is None:
                continue
            worst = worst_state(r.hops)
            if not self.s.judge_loop:  # 루프 없이 볼 때 — 그 실행 DEP 표본으로 계통별 판정(루프와 같은 복귀 규칙 FMC_RECOVER_K)
                v = self.svc._judgement(rid, eq, t)
                judged += v.get("wafers_judged", 0)
                if v.get("anomalies"):
                    anomalies[eq] = v["anomalies"]
            anoms = anomalies.get(eq, [])
            value_alarm = bool(anoms)
            if value_alarm:
                alarm_svids[eq] = list(dict.fromkeys(int(x["svid"]) for a in anoms for x in a.get("sensors") or []))
            state = "down" if worst == "down" else "delayed" if worst == "delayed" else \
                "anomaly" if value_alarm else "normal"
            own = {h.state for h in r.hops}
            states = [k for k, hs in (("down", DOWN), ("delayed", DELAYED)) if hs in own]
            states += ["anomaly"] if value_alarm else []
            lt = latest.get(eq, {})
            eq_hop = next((h for h in r.hops if h.hop_kind == "equipment"), None)
            seen = [x for x in (lt.get("received_ts"), eq_hop.last_seen if eq_hop else None) if x is not None]
            last_rx = max(seen) if seen else None
            items.append({
                "equipment_id": eq, "state": state,
                "last_rx_age_s": None if last_rx is None else round(max((t - last_rx).total_seconds(), 0.0), 1),
                "lot_id": lt.get("lot_id"), "wafer_id": lt.get("wafer_id"), "recipe_id": lt.get("recipe_id"),
                "step_id": lt.get("step_id"), "chamber_id": lt.get("chamber_id"),
                # 기존 계약 필드(W1-P4-02) — 그대로 둔다
                "worst_state": worst, "diagnosis": self.svc.diagnosis_dict(r, self.s.tz_offset_h), "value_alarm": value_alarm,
                # 0.3.0 동시 다발 이상
                "states": states or ["normal"],
                "value_anomalies": [brief(a) for a in anoms],
                "path_faults": self.svc.faults_list(r, self.s.delayed_x),
            })
        return items, judged, latest, alarm_svids, anomalies

    def list_equipment(self, run_id: str | None) -> dict:
        rid = self.svc.run_id(run_id)
        if rid is None:
            return {"as_of": iso(datetime.now(timezone.utc)), "items": [], "simulated": True}
        snap, view = self._view(rid)
        return {"as_of": iso(snap.t), "run_id": rid, "items": [dict(i) for i in view["items"]], "simulated": True}

    def day_start(self, t: datetime) -> datetime:
        off = timedelta(hours=self.s.tz_offset_h)
        local = (t.astimezone(timezone.utc) + off).replace(hour=0, minute=0, second=0, microsecond=0)
        return local - off

    def line_summary(self, run_id: str | None) -> dict:
        rid = self.svc.run_id(run_id)
        if rid:
            snap, view = self._view(rid)
            t, items, judged, alarms_today = snap.t, view["items"], view["judged"], view["alarms_today"]
        else:
            t, items, judged, alarms_today = datetime.now(timezone.utc), [], 0, 0
        count = {k: sum(1 for i in items if i["state"] == k) for k in ("normal", "delayed", "down", "anomaly")}
        ages = [i["last_rx_age_s"] for i in items if i["last_rx_age_s"] is not None]
        if self.loop is not None:
            kpi = self.loop.kpi()
        else:
            kpi = {"fp_rate": None, "detection_rate": None, "injected_events": 0, "detected_events": 0,
                   "detect_delay_wafers_p50": None, "judged_wafers": judged, "source": "computed"}
        return {"as_of": iso(t), "run_id": rid, "equipment_total": len(items), **count,
                "freshness_max_s": max(ages) if ages else None,
                "alarms_today": alarms_today,
                "faults_total": sum(len(i["value_anomalies"]) + len(i["path_faults"]) for i in items),
                "kpi": kpi, "simulated": True}

    # ---------- 값 판정(루프 켜짐이면 장비 행과 같은 계통 결과) ----------
    def judgement(self, eq: str, run_id: str | None) -> dict:
        """GET /judgement. 루프 꺼짐 = FmcData.judgement 그대로(계통별 계산). 루프 켜짐 = 계산 결과에 anomalies와 단일 필드(맨 앞 계통)를
        장비 행(_view, ops.alert 계통별 전이 + 루프 메모리)과 같은 값으로 덮는다 — 표·배너·패널이 같은 이상을 보게."""
        out = self.svc.judgement(eq, run_id)
        if not self.s.judge_loop:
            return out
        _snap, view = self._view(out["run_id"])
        anoms = [dict(a) for a in view["anomalies"].get(eq, [])]
        out["anomalies"] = anoms
        if anoms:
            a = anoms[0]
            out.update({"alarm": True, "rule": a["rule"], "sensors": a.get("sensors") or [],
                        "classification": a["classification"], "recommended_action": a["recommended_action"],
                        "auto_requalify": bool(a.get("auto_requalify")), "wafer_id": a.get("wafer_id"),
                        "chamber_id": a.get("chamber_id")})
            c = CLASSES.get(a["classification"].get("code"))
            if c:
                out.update({"why": c["why"], "checks": c["checks"]})
        if self.loop is not None:  # 재시작 직후 '기준선 학습 중'을 '정상'과 구분해서 보여 준다(계약 BaselineProgress)
            bl = self.loop.baseline_status(eq)
            out["baseline"] = bl
            if bl["state"] == "learning" and not anoms:
                out.update({"alarm": False, "rule": None, "sensors": [], "anomalies": [], "auto_requalify": False,
                            "recommended_action": f"{bl['note']} — 판정 전"})
        return out

    # ---------- 장비 스냅숏(W1-P3-06 K) ----------
    def equipment_snapshot(self, eq: str, run_id: str | None) -> dict:
        """장비 1대 지금 상태 + 센서별 최근 값. 상태는 화면 상태(_view, 판정 루프 스냅숏)와 같다.
        value = 그 센서의 가장 최근 표본(진행 중 웨이퍼, 없으면 직전 웨이퍼). expected = DEP 단계 웨이퍼 평균의 기대값
        (value_model: 장비 기준선 + 기울기 × 세정 후 매수 — 판정 루프가 배운 기준선, 없으면 센서 공칭 평균). DEP 밖 단계(설정값
        단계)의 표본은 기대값과 비교하지 않는다. state: missing = 최근 MISSING_S초 표본 없음, anomaly = 지금 이상인 모든 값 계통의
        알람 센서(W1-P3-06 Q — 장비 그림 이름표 적색), 그 밖 normal."""
        rid = self._rid(run_id)
        snap, view = self._view(rid)
        cur = self._eq_snaps.get((rid, eq))
        if cur is not None and cur[0] is snap:
            return cur[1]
        item = next((i for i in view["items"] if i["equipment_id"] == eq), None)
        if item is None:
            raise NotFound(f"설비 {eq} 없음(run_id={rid})")
        t = snap.t
        rows = self.repo.latest_samples(rid, eq, t - timedelta(seconds=SNAPSHOT_WINDOW_S), t)
        by = {int(r[0]): r for r in rows}
        base = None
        if self.loop is not None:
            st = getattr(self.loop, "values", {}).get(eq)
            base = st.base if st is not None else None
        # 가장 최근 웨이퍼 표본(세정 후 매수가 있는 행)의 웨이퍼 = 진행 중(또는 직전) 웨이퍼. 세정 레시피 행은 매수가 없다
        newest = max((r for r in rows if r[7] is not None), key=lambda r: r[2], default=None)
        since = newest[7] if newest is not None else None
        svids = set(view["alarm_svids"].get(eq, [])) if item["value_alarm"] else set()
        sensors = []
        for sv in sorted(set(by) | set(SV)):
            r = by.get(sv)
            value, ts, name, unit = (r[1], r[2], r[3], r[4]) if r else (None, None, None, None)
            sen = SV.get(sv)
            exp = expected(sen, since or 0, base) if sen is not None else None
            if r is None or value is None or (t - ts).total_seconds() > MISSING_S:
                state = "missing"
            elif sv in svids:
                state = "anomaly"
            else:
                state = "normal"
            sensors.append({"svid": sv, "sensor_name": name or (sen.name if sen else str(sv)),
                            "unit": unit or (sen.unit if sen else None),
                            "value": _r(None if value is None else float(value)), "expected": _r(exp),
                            "state": state, "last_ts": iso(ts)})
        out = {"equipment_id": eq, "run_id": rid, "state": item["state"], "step_id": item["step_id"],
               "wafer_id": item["wafer_id"], "lot_id": item["lot_id"], "wafers_since_clean": since,
               "as_of": iso(t), "sensors": sensors, "simulated": True}
        self._eq_snaps[(rid, eq)] = (snap, out)
        return out

    # ---------- 센서 목록 ----------
    def sensors(self, eq: str, run_id: str | None) -> dict:
        rid = self._rid(run_id)
        self._need_eq(rid, eq)
        t = self.svc.now(rid)
        lo, hi = self._window(t)
        rows = self.repo.sensor_list(rid, eq, lo, hi)
        # 샘플링 Hz = 최근 2분 (웨이퍼, Step)마다 (표본 수 − 1) / (끝 − 첫)의 중앙값. fmc-live는 Step마다 표본 위상을 새로 잡아
        # 웨이퍼 전체로 재면 0.2 Hz가 0.36으로 나온다. 한 웨이퍼만 보면 0.2 Hz 센서는 2점 있는 Step이 없을 수 있어 여러 웨이퍼를 본다
        hz: dict[int, list[float]] = {}
        for svid, _w, _step, n, a, b in self.repo.sampling(rid, eq, max(lo, hi - timedelta(seconds=120)), hi):
            span = (b - a).total_seconds()
            if n >= 2 and span > 0:
                hz.setdefault(int(svid), []).append((n - 1) / span)
        items = [{"svid": int(sv), "sensor_name": name or (SV[sv].name if sv in SV else str(sv)),
                  "unit": unit or (SV[sv].unit if sv in SV else None),
                  "sampling_hz": round(statistics.median(hz[sv]), 3) if hz.get(sv) else None,
                  "fdc_item": int(sv) in SV} for sv, name, unit in rows]
        return {"equipment_id": eq, "run_id": rid, "as_of": iso(t), "items": items, "simulated": True}

    # ---------- 웨이퍼 요약값 ----------
    def _wafer_values(self, rid, eq, svid, ws, lo, hi, cfg, mode, stat) -> tuple[list[float | None], str | None, str | None]:
        """웨이퍼마다 요약값. W1-P3-06 O: (웨이퍼, 행 수, 마지막 표본 시각)이 같으면 같은 값이라 다시 계산하지 않는다(설정 키별) —
        TTTM 50매 × 8대를 5초마다 다시 계산하던 비용(약 0.3초)을 새 웨이퍼만으로 줄인다. 늦게 온 표본이 있으면 행 수가 바뀌어 다시 계산."""
        key = (rid, eq, svid, cfg.key(), mode, stat)
        sig = {w["wafer_id"]: (w["wafer_id"], w.get("n_rows"), w.get("last_ts")) for w in ws}
        with self._wv_lock:
            memo = dict(self._wv.get(key, {}))
            name, unit = self._wv_meta.get(key, (None, None))
        need = [w for w in ws if w.get("n_rows") is None or sig[w["wafer_id"]] not in memo]
        if need:
            vals, nm, un = self._wafer_values_db(rid, eq, svid, need, lo, hi, cfg, mode, stat)
            name, unit = name or nm, unit or un
            fresh = {sig[w["wafer_id"]]: v for w, v in zip(need, vals) if w.get("n_rows") is not None}
            memo.update(fresh)
            with self._wv_lock:
                cur = self._wv.setdefault(key, {})
                cur.update(fresh)
                if len(cur) > 1000:  # 오래된 것부터(넣은 순서) 버린다
                    for k in list(cur)[: len(cur) - 1000]:
                        cur.pop(k, None)
                self._wv_meta[key] = (name, unit)
            got = dict(zip((w["wafer_id"] for w in need), vals))
        else:
            got = {}
        out = [got[w["wafer_id"]] if w["wafer_id"] in got else memo.get(sig[w["wafer_id"]]) for w in ws]
        return out, name, unit

    def _wafer_values_db(self, rid, eq, svid, ws, lo, hi, cfg, mode, stat) -> tuple[list[float | None], str | None, str | None]:
        ids = [w["wafer_id"] for w in ws]
        pts: dict[str, list[RawPoint]] = {}
        name = unit = None
        for wid, step, ts, value, nm, un in self.repo.wafer_points(rid, eq, svid, ids, lo, hi):
            pts.setdefault(wid, []).append(RawPoint(ts, None if value is None else float(value), step))
            name, unit = name or nm, unit or un
        starts: dict[str, dict[str, datetime]] = {}
        for wid, step, a, _b in self.repo.step_bounds(rid, eq, ids, lo, hi):
            starts.setdefault(wid, {})[step] = a
        out = []
        for w in ws:
            raw = pts.get(w["wafer_id"], [])
            if mode == "raw":
                out.append(raw_summary(raw, (stat,))[stat])
            else:
                st = starts.get(w["wafer_id"], {})
                out.append(summarize(series(mark(raw, cfg, st), cfg, st), (stat,))[stat])
        return out, name, unit

    def _marks(self, eq: str) -> tuple[dict[str, dict], set[str]]:
        """판정 루프의 (알람 웨이퍼 → {rule, svids}, 기준선 제외 웨이퍼). 루프가 없으면 빈 값."""
        if self.loop is None or not hasattr(self.loop, "wafer_marks"):
            return {}, set()
        return self.loop.wafer_marks(eq)

    def _baseline(self, rid, eq, svid, cfg, mode, stat, t: datetime) -> dict | None:
        """추세·TTTM 기준선 — 판정 루프와 같은 방식으로 고른 정상 웨이퍼 n매(FMC_TREND_BASELINE_WAFERS, 기본 25 = 루프):
        그 실행 처음 2n매 후보에서 ① 루프가 알람 냈거나 주입 정답이 이상·모름인 웨이퍼(wafer_marks) ② 튀는 값
        (중앙값 ± 4 × max(1.4826·MAD, 공칭 σ), value_judge.screen_values)을 빼고 앞에서 n매. W1-P3-06 O: 전에는 처음 10매를
        그대로 써서, 보존 60분 창 앞쪽의 지난 A06 웨이퍼(OES 52)가 섞여 σ 8.87 — 지금 A06 웨이퍼(−6.8σ)가 띠 안에 들어갔다."""
        n = self.s.trend_baseline_wafers
        prior = SV.get(svid) if (mode == "pre" and stat == "mean") else None
        key = (rid, eq, svid, cfg.key(), mode, stat, n)
        with self._lock:
            if key in self._base_cache:
                return self._base_cache[key]
        anchor = self.repo.run_anchor(rid)
        if anchor is None:
            return None
        lo, hi = anchor - timedelta(seconds=60), min(anchor + timedelta(seconds=self.s.baseline_scan_s), t)  # 판정 시각 뒤 자료는 안 씀
        ws = self.repo.wafers(rid, eq, svid, lo, hi, 2 * n, newest=False)
        vals, _, _ = self._wafer_values(rid, eq, svid, ws, lo, hi, cfg, mode, stat)
        _, skip = self._marks(eq)
        pairs = [(w, v) for w, v in zip(ws, vals) if v is not None and w["wafer_id"] not in skip]
        slope = prior.slope if prior is not None else 0.0
        ok = screen_values([v - slope * (w.get("since") or 0) for w, v in pairs], prior.sd if prior is not None else 0.0)
        kept = [p for p, a in zip(pairs, ok) if a][:n]
        base = fit_baseline(kept, min_n=max(3, n // 2), prior=prior)
        if len(kept) >= n:  # 기준선 웨이퍼가 다 모였을 때만 고정(그 전에는 매번 다시 배움)
            with self._lock:
                self._base_cache[key] = base
        return base

    # ---------- 추세 ----------
    def trend(self, eq: str, svid: int, wafers: int, mode: str, stat: str | None, run_id: str | None) -> dict:
        rid = self._rid(run_id)
        self._need_eq(rid, eq)
        cfg = self.store.get()
        stat = stat or cfg.summary[0]
        t = self.svc.now(rid)
        lo, hi = self._window(t)
        ws = self.repo.wafers(rid, eq, svid, lo, hi, wafers, newest=True)
        vals, name, unit = self._wafer_values(rid, eq, svid, ws, lo, hi, cfg, mode, stat)
        base = self._baseline(rid, eq, svid, cfg, mode, stat, t)
        alarms, _ = self._marks(eq)
        points = []
        zs: list[float | None] = []
        for w, v in zip(ws, vals):
            exp = expected_at(base, w.get("since"))
            sd = base["sigma"] if base else None
            z = (v - exp) / sd if (v is not None and exp is not None and sd) else None
            zs.append(z)
            rule = flag_rule(zs)
            a = alarms.get(w["wafer_id"])
            if rule is None and a is not None and svid in a["svids"]:
                # 판정 루프가 이 센서로 알람 낸 웨이퍼 — 추세 규칙(5σ·3매 3σ)에 안 걸려도 적색(같은 판정). 규칙은 그 센서 계통의 것
                rule = (a.get("rules") or {}).get(svid) or a["rule"]
            flagged = rule is not None
            points.append({"wafer_id": w["wafer_id"], "lot_id": w.get("lot_id"), "chamber_id": w.get("chamber_id"),
                           "wafers_since_clean": w.get("since"), "ts": iso(w["first_ts"]), "value": _r(v),
                           "expected": _r(exp), "ucl": _r(exp + SIGMA_K * sd) if exp is not None and sd is not None else None,
                           "lcl": _r(exp - SIGMA_K * sd) if exp is not None and sd is not None else None,
                           "z": _r(z, 3), "flagged": flagged, "rule": rule})
        if name is None and svid in SV:
            name, unit = SV[svid].name, SV[svid].unit
        return {"equipment_id": eq, "run_id": rid, "as_of": iso(t), "svid": svid, "sensor_name": name, "unit": unit,
                "stat": stat, "mode": mode, "baseline": public_baseline(base), "points": points,
                "baseline_points": (base or {}).get("points", []), "config": cfg.to_dict(), "simulated": True}

    # ---------- 웨이퍼 trace ----------
    def trace(self, eq: str, wafer_id: str, svid: int, mode: str, run_id: str | None) -> dict:
        rid = self._rid(run_id)
        self._need_eq(rid, eq)
        cfg = self.store.get()
        t = self.svc.now(rid)
        lo, hi = self._window(t)
        rows = self.repo.wafer_points(rid, eq, svid, [wafer_id], lo, hi)
        if not rows:  # 오래된 웨이퍼 — 실행 전체에서 다시 찾는다
            anchor = self.repo.run_anchor(rid) or lo
            lo = anchor - timedelta(seconds=60)
            rows = self.repo.wafer_points(rid, eq, svid, [wafer_id], lo, hi)
        if not rows:
            raise NotFound(f"웨이퍼 {wafer_id}의 SVID {svid} 표본 없음(설비 {eq}, run_id={rid})")
        raw = [RawPoint(ts, None if v is None else float(v), step) for _w, step, ts, v, _n, _u in rows]
        bounds = sorted(self.repo.step_bounds(rid, eq, [wafer_id], lo, hi), key=lambda b: b[2])
        starts = {step: a for _w, step, a, _b in bounds}
        marked = mark(raw, cfg, starts)
        pre = series(marked, cfg, starts)
        pts = marked if mode == "raw" else pre
        counts = {k: sum(1 for p in marked if p.status == k) for k in (KEPT, EXCLUDED, FILLED)}
        name, unit = rows[0][4], rows[0][5]
        return {"equipment_id": eq, "wafer_id": wafer_id, "run_id": rid, "svid": svid,
                "sensor_name": name or (SV[svid].name if svid in SV else None),
                "unit": unit or (SV[svid].unit if svid in SV else None), "mode": mode,
                "steps": [{"step_id": s, "start_ts": iso(a), "end_ts": iso(b), "selected": s in cfg.steps}
                          for _w, s, a, b in bounds],
                "points": [p.as_dict() for p in pts], "counts": counts,
                "summary": {"pre": {k: _r(v) for k, v in summarize(pre, SUMMARY_STATS).items()},
                            "raw": {k: _r(v) for k, v in raw_summary(raw, SUMMARY_STATS).items()}},
                "config": cfg.to_dict(), "simulated": True}

    # ---------- 설비 비교(TTTM) ----------
    def tttm(self, svid: int, stat: str | None, run_id: str | None) -> dict:
        """(실행, SVID, 요약값, 전처리 설정 키)마다 FMC_TTTM_TTL_S(15초) 동안 재사용. 동시 요청은 잠금으로 한 번만 계산."""
        rid = self._rid(run_id)
        cfg = self.store.get()
        stat = stat or cfg.summary[0]
        key = (rid, svid, stat, cfg.key())
        t = self.svc.now(rid)
        ttl = 0.0 if self.s.snapshot_ttl_s == 0 else self.s.tttm_ttl_s  # W1-P3-06 O: 웨이퍼 1매(15초)에 한 번
        hit = self._tttm.get(key)
        if hit is not None and fresh_enough(hit[0], hit[1], t, ttl):
            return hit[2]
        with self._tttm_lock:
            hit = self._tttm.get(key)
            if hit is not None and fresh_enough(hit[0], hit[1], t, ttl):
                return hit[2]
            out = self._tttm_compute(rid, svid, stat, cfg, t)
            self._tttm = {k: v for k, v in self._tttm.items() if time.monotonic() - v[1] <= max(ttl, 1.0)}
            self._tttm[key] = (t, time.monotonic(), out)
            return out

    def _tttm_compute(self, rid: str, svid: int, stat: str, cfg: PreprocessConfig, t: datetime) -> dict:
        """설비 비교(W1-P3-06 O 규칙). 장비마다 최근 FMC_TTTM_WAFERS매(판정 루프 알람·주입 웨이퍼 제외)의 요약값으로:
        1. 공통 기울기 b = 장비 안 회귀(값 ~ 세정 후 매수)를 장비 8대 합쳐 한 번(공분산분석). 장비마다 세정 주기 위치가 달라
           (EQP-01 1매째 ↔ EQP-08 21매째) 평균만 비교하면 HTR_OUT(+0.4 %/매)·HF_VRMS 같은 센서는 위치 차이만으로 수 σ가 난다.
        2. 보정 평균 = 장비 평균 − b × (장비 평균 매수 − 전체 평균 매수).
        3. σ = 장비 안 잔차 표준편차(합침), 센서 공칭 σ(value_model) 아래로는 내려가지 않음(평균 요약값일 때).
        4. delta_sigma = (보정 평균 − 나머지 장비 보정 평균의 평균) / σ. 매칭 점검 = |delta_sigma| ≥ 3 이고 그 장비 n ≥ 10매,
           비교 장비 3대 이상.
        전(W1-P3-06 K까지): 세정 위치 보정 없이 20매 평균 − 라인 평균(자기 포함), σ = 장비 기준선 σ — 정상 운전에도 EQP-07 HTR_OUT
        +3.1σ·HF_VRMS +3.4σ, EQP-01 −3.5σ처럼 '매칭 점검'이 떴다."""
        lo, hi = self._window(t)
        prior = SV.get(svid) if stat == "mean" else None
        per = []
        for eq in self.repo.equipment_ids(rid):
            ws = self.repo.wafers(rid, eq, svid, lo, hi, self.s.tttm_wafers, newest=True)
            vals = self._wafer_values(rid, eq, svid, ws, lo, hi, cfg, "pre", stat)[0]
            _, skip = self._marks(eq)
            pts = [(float(w.get("since") or 0), v) for w, v in zip(ws, vals) if v is not None and w["wafer_id"] not in skip]
            per.append((eq, pts))
        sxx = sxy = 0.0
        for _eq, pts in per:
            if len(pts) >= 2:
                sm, ym = statistics.fmean(p[0] for p in pts), statistics.fmean(p[1] for p in pts)
                sxx += sum((a - sm) ** 2 for a, _ in pts)
                sxy += sum((a - sm) * (y - ym) for a, y in pts)
        slope = sxy / sxx if sxx > 0 else 0.0
        all_s = [a for _eq, pts in per for a, _ in pts]
        s_ref = statistics.fmean(all_s) if all_s else 0.0
        rows, ss, dof = [], 0.0, 0
        for eq, pts in per:
            if not pts:
                rows.append({"equipment_id": eq, "mean": None, "raw_mean": None, "n_wafers": 0})
                continue
            sm, ym = statistics.fmean(p[0] for p in pts), statistics.fmean(p[1] for p in pts)
            ss += sum((y - ym - slope * (a - sm)) ** 2 for a, y in pts)
            dof += len(pts) - 1
            rows.append({"equipment_id": eq, "mean": ym - slope * (sm - s_ref), "raw_mean": ym, "n_wafers": len(pts)})
        dof -= 1 if sxx > 0 else 0
        sigma = math.sqrt(ss / dof) if dof > 0 else None
        if prior is not None:
            sigma = max(sigma or 0.0, prior.sd)
        ok = [r for r in rows if r["mean"] is not None and r["n_wafers"] >= TTTM_MIN_WAFERS]
        means = [r["mean"] for r in rows if r["mean"] is not None]
        grand = statistics.fmean(means) if means else None
        for r in rows:
            others = [o["mean"] for o in ok if o is not r]
            d = (r["mean"] - statistics.fmean(others)) / sigma if (r["mean"] is not None and others and sigma) else None
            r["delta_sigma"] = _r(d, 3)
            r["sigma"] = _r(sigma)
            r["matching_check"] = bool(d is not None and abs(d) >= TTTM_K and r["n_wafers"] >= TTTM_MIN_WAFERS
                                       and len(others) >= TTTM_MIN_EQ - 1)
            r["mean"], r["raw_mean"] = _r(r["mean"]), _r(r["raw_mean"])
        return {"run_id": rid, "as_of": iso(t), "svid": svid, "stat": stat, "grand_mean": _r(grand),
                "pooled_sigma": _r(sigma), "slope_per_wafer": _r(slope), "since_ref": _r(s_ref, 3),
                "rule": {"k_sigma": TTTM_K, "min_wafers": TTTM_MIN_WAFERS, "min_equipment": TTTM_MIN_EQ},
                "items": rows, "simulated": True}


def brief(a: dict) -> dict:
    """ValueAnomaly → ValueAnomalyBrief(0.3.0 — 표·배너 머리): 계통·분류·대표 센서·|z| 최대 z·시작 시각."""
    top = max(a.get("sensors") or [{"z": 0.0}], key=lambda x: abs(x.get("z") or 0.0))
    return {"group": a["group"], "label": a["classification"]["label"], "svid": int(a["svid"]), "sensor": a["sensor"],
            "z": float(top.get("z") or 0.0), "since": a.get("since")}


def fit_baseline(pairs: list[tuple[dict, float]], min_n: int = 3, prior=None) -> dict | None:
    """기준선 웨이퍼(w, 요약값) → {mean, sigma, slope_per_wafer, since_ref, n, points}. min_n매 미만이면 None
    (σ를 2~3매로 잡으면 띠가 너무 좁아 정상 웨이퍼가 이탈로 보인다 — 기본 기준선 매수의 절반, 최소 3).
    prior(value_model.Sensor)가 있으면 기울기는 prior.slope(배우지 않음), σ는 prior.sd 아래로 내려가지 않는다."""
    if len(pairs) < max(min_n, 3):
        return None
    ys = [v for _, v in pairs]
    ss = [w.get("since") for w, _ in pairs]
    has_since = all(s is not None for s in ss)
    use_slope = has_since and len(set(ss)) >= 3 and max(ss) - min(ss) >= 4
    my = statistics.fmean(ys)
    slope, sref = 0.0, statistics.fmean(ss) if has_since else None
    learned = use_slope and prior is None
    if prior is not None and has_since:
        slope, use_slope = prior.slope, True
    elif use_slope:
        sxx = sum((s - sref) ** 2 for s in ss)
        slope = sum((s - sref) * (y - my) for s, y in zip(ss, ys)) / sxx
    res = [y - (my + slope * ((s - sref) if use_slope else 0.0)) for s, y in zip(ss, ys)]
    dof = len(ys) - (2 if learned else 1)
    sigma = math.sqrt(sum(r * r for r in res) / dof) if dof > 0 else 0.0
    if prior is not None:
        sigma = max(sigma, prior.sd)
    return {"mean": my, "sigma": sigma, "slope_per_wafer": slope, "since_ref": sref, "n": len(ys),
            "points": [{"wafer_id": w["wafer_id"], "ts": iso(w["first_ts"]), "value": _r(v),
                        "wafers_since_clean": w.get("since")} for w, v in pairs]}


def flag_rule(zs: list[float | None]) -> str | None:
    """마지막 점의 적색 규칙(판정 루프 값 규칙과 같은 뜻): |z| ≥ 5 → sigma5_single, 직전 2매와 함께 같은 쪽 |z| > 3 → run3_sigma3"""
    z = zs[-1] if zs else None
    if z is None:
        return None
    if abs(z) >= 5:
        return "sigma5_single"
    last3 = zs[-3:]
    if len(last3) == 3 and all(x is not None and abs(x) > SIGMA_K and (x > 0) == (z > 0) for x in last3):
        return "run3_sigma3"
    return None


def expected_at(base: dict | None, since) -> float | None:
    if base is None:
        return None
    if since is None or base["since_ref"] is None:
        return base["mean"]
    return base["mean"] + base["slope_per_wafer"] * (since - base["since_ref"])


def public_baseline(base: dict | None) -> dict | None:
    if base is None:
        return None
    m, sd = base["mean"], base["sigma"]
    return {"mean": _r(m), "sigma": _r(sd), "ucl": _r(m + SIGMA_K * sd), "lcl": _r(m - SIGMA_K * sd),
            "learned_from_wafers": base["n"], "slope_per_wafer": _r(base["slope_per_wafer"]),
            "since_ref": _r(base["since_ref"], 3)}


__all__ = ["Monitor", "PreprocessStore", "ConfigError", "MODES", "fit_baseline", "expected_at", "flag_rule"]
