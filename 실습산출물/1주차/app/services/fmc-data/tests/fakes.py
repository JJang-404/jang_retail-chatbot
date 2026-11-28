"""외부 의존 가짜 — 메모리 Repo(PgRepo와 같은 뜻의 조회·적재)와 고정 시계. 단위 테스트는 DB·시계·네트워크 없이 돈다."""

from __future__ import annotations

from datetime import datetime

from fmc_data.loader import parse_ts
from fmc_data.path_engine import HopSeries, PathInput
from fmc_data.repo import UpstreamError, hop_kind_of, merge_logs


def _msg_group(message) -> str | None:
    import json

    try:
        m = json.loads(message) if isinstance(message, str) and message.startswith("{") else {}
    except ValueError:
        return None
    return m.get("group") if isinstance(m, dict) else None


class FixedClock:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self, _run_id: str) -> datetime:
        return self.t


class FakeRepo:
    def __init__(self):
        self.hb: dict[tuple[str, str], dict] = {}  # (run_id, collect_id) → 행
        self.tr: dict[tuple[str, str], dict] = {}
        self.alert_rows: list[dict] = []
        self.down = False

    def _chk(self):
        if self.down:
            raise UpstreamError("가짜 DB 꺼짐")

    # ---- 적재 ----
    def load(self, records: list[dict], ingested_ts: datetime, run_id: str) -> tuple[int, int]:
        ins = tot = 0
        for r in records:
            tbl = {"trace": self.tr, "heartbeat": self.hb}.get(r["record_type"])
            if tbl is None:
                continue
            tot += 1
            key = (run_id, r["collect_id"])
            if key in tbl:
                continue
            tbl[key] = {**r, "run_id": run_id, "ingested_ts": ingested_ts, "received": parse_ts(r["received_ts"]),
                        "event": parse_ts(r["event_ts"])}
            ins += 1
        return ins, tot - ins

    def insert_alerts(self, run_id: str, rows: list[dict]) -> None:
        for r in rows:
            self.alert_rows.append({**r, "run_id": run_id, "alert_id": len(self.alert_rows) + 1})

    def reset_run(self, run_id: str) -> None:
        self.hb = {k: v for k, v in self.hb.items() if k[0] != run_id}
        self.tr = {k: v for k, v in self.tr.items() if k[0] != run_id}
        self.alert_rows = [a for a in self.alert_rows if a["run_id"] != run_id]

    # ---- 조회 ----
    def ping(self) -> None:
        self._chk()

    def latest_run_id(self):
        self._chk()
        runs: dict[str, datetime] = {}
        for r in self.hb.values():
            runs[r["run_id"]] = max(runs.get(r["run_id"], r["ingested_ts"]), r["ingested_ts"])
        return max(runs, key=runs.get) if runs else None

    def _rows(self, tbl, run_id, eq=None):
        return [r for r in tbl.values() if r["run_id"] == run_id and (eq is None or r["equipment_id"] == eq)]

    def run_anchor(self, run_id):
        xs = [r["ingested_ts"] for r in self._rows(self.hb, run_id) + self._rows(self.tr, run_id)]
        return min(xs) if xs else None

    def max_ingested(self, run_id):
        xs = [r["ingested_ts"] for r in self._rows(self.hb, run_id) + self._rows(self.tr, run_id)]
        return max(xs) if xs else None

    def equipment_ids(self, run_id):
        self._chk()
        return sorted({r["equipment_id"] for r in self._rows(self.hb, run_id)})

    def has_equipment(self, run_id, eq):
        self._chk()
        return bool(self._rows(self.hb, run_id, eq) or self._rows(self.tr, run_id, eq))

    def path_input(self, run_id, eq, start, as_of):
        self._chk()
        rows = self._rows(self.hb, run_id, eq)
        if not rows:
            return None
        hops: dict[str, HopSeries] = {}
        by: dict[str, list] = {}
        kinds = {}
        for r in rows:
            kinds[r["hop_id"]] = hop_kind_of(r["hb_kind"], r.get("hop_kind"))
            if r["ingested_ts"] <= as_of:
                by.setdefault(r["hop_id"], []).append((r["ingested_ts"], r["received"], float(r["expected_interval_s"]),
                                                       r["event"]))
        for h, k in kinds.items():
            hops[h] = HopSeries(h, k, by.get(h, []))
        stage = sorted({r["ingested_ts"] for r in self._rows(self.tr, run_id, eq) if r["ingested_ts"] <= as_of})
        return PathInput(eq, list(hops.values()), stage, self.run_anchor(run_id))

    def value_rows(self, run_id, eq, step_id, as_of, rx_from=None):
        self._chk()
        out = [(r.get("wafer_id"), r.get("chamber_id"), r.get("wafers_since_clean"), r["svid"], r["value"], r["event"])
               for r in self._rows(self.tr, run_id, eq)
               if r.get("step_id") == step_id and r["ingested_ts"] <= as_of and r.get("value") is not None
               and r.get("wafer_id") and (rx_from is None or r["received"] > rx_from)]
        return sorted(out, key=lambda x: (x[5], x[3]))

    # ---- W1-P3-06 ----
    def _win(self, run_id, eq, rx_from, rx_to):
        return [r for r in self._rows(self.tr, run_id, eq)
                if rx_from < r["received"] <= rx_to and r["ingested_ts"] <= rx_to]

    def latest_trace(self, run_id, as_of, start, equipment_ids=None):
        self._chk()
        out = {}
        for r in sorted(self._win(run_id, None, start, as_of), key=lambda r: r["received"]):
            if equipment_ids is not None and r["equipment_id"] not in equipment_ids:
                continue
            out[r["equipment_id"]] = {"received_ts": r["received"], "lot_id": r.get("lot_id"), "wafer_id": r.get("wafer_id"),
                                      "recipe_id": r.get("recipe_id"), "step_id": r.get("step_id"),
                                      "chamber_id": r.get("chamber_id")}
        return out

    def wafers(self, run_id, eq, svid, rx_from, rx_to, n, newest):
        self._chk()
        by: dict[str, dict] = {}
        for r in self._win(run_id, eq, rx_from, rx_to):
            if r["svid"] != svid or not r.get("wafer_id"):
                continue
            w = by.setdefault(r["wafer_id"], {"wafer_id": r["wafer_id"], "first_ts": r["event"], "last_ts": r["event"],
                                              "lot_id": r.get("lot_id"), "chamber_id": r.get("chamber_id"),
                                              "since": r.get("wafers_since_clean"), "n_rows": 0})
            w["first_ts"], w["last_ts"] = min(w["first_ts"], r["event"]), max(w["last_ts"], r["event"])
            w["n_rows"] += 1
        ws = sorted(by.values(), key=lambda w: w["first_ts"])
        return ws[-n:] if newest else ws[:n]

    def wafer_points(self, run_id, eq, svid, wafer_ids, rx_from, rx_to):
        self._chk()
        ids = set(wafer_ids)
        rows = [(r["wafer_id"], r.get("step_id"), r["event"], r.get("value"), r.get("sensor_name"), r.get("unit"))
                for r in self._win(run_id, eq, rx_from, rx_to) if r["svid"] == svid and r.get("wafer_id") in ids]
        return sorted(rows, key=lambda x: x[2])

    def step_bounds(self, run_id, eq, wafer_ids, rx_from, rx_to):
        self._chk()
        ids, by = set(wafer_ids), {}
        for r in self._win(run_id, eq, rx_from, rx_to):
            if r.get("wafer_id") in ids:
                k = (r["wafer_id"], r.get("step_id"))
                a, b = by.get(k, (r["event"], r["event"]))
                by[k] = (min(a, r["event"]), max(b, r["event"]))
        return sorted(((w, s, a, b) for (w, s), (a, b) in by.items()), key=lambda x: x[2])

    def sensor_list(self, run_id, eq, rx_from, rx_to):
        self._chk()
        by = {}
        for r in self._win(run_id, eq, rx_from, rx_to):
            by[r["svid"]] = (r["svid"], r.get("sensor_name"), r.get("unit"))
        return [by[k] for k in sorted(by)]

    def sampling(self, run_id, eq, rx_from, rx_to):
        self._chk()
        by = {}
        for r in self._win(run_id, eq, rx_from, rx_to):
            if r.get("wafer_id"):
                k = (r["svid"], r["wafer_id"], r.get("step_id"))
                n, a, b = by.get(k, (0, r["event"], r["event"]))
                by[k] = (n + 1, min(a, r["event"]), max(b, r["event"]))
        return [(sv, w, st, n, a, b) for (sv, w, st), (n, a, b) in by.items()]

    def latest_samples(self, run_id, eq, rx_from, as_of):
        self._chk()
        by = {}
        for r in sorted(self._win(run_id, eq, rx_from, as_of), key=lambda r: r["event"]):
            by[r["svid"]] = (r["svid"], r.get("value"), r["event"], r.get("sensor_name"), r.get("unit"), r.get("step_id"),
                             r.get("wafer_id"), r.get("wafers_since_clean"))
        return [by[k] for k in sorted(by)]

    # ---- W1-P3-06 K: path_store가 새 행만 읽는 조회(PgRepo와 같은 뜻) ----
    def calls(self, name):
        return self.call_log.count(name) if hasattr(self, "call_log") else 0

    def _log(self, name):
        if not hasattr(self, "call_log"):
            self.call_log = []
        self.call_log.append(name)

    def hb_summary(self, run_id, until):
        self._chk()
        self._log("hb_summary")
        acc = {}
        for r in self._rows(self.hb, run_id):
            if r["ingested_ts"] > until:
                continue
            k = (r["equipment_id"], r["hop_id"])
            a = acc.get(k)
            row = (r["ingested_ts"], r["received"], float(r["expected_interval_s"]), r["hb_kind"], r.get("hop_kind"))
            if a is None:
                acc[k] = list(row)
            else:
                for i in range(5):
                    if row[i] is not None and (a[i] is None or row[i] > a[i]):
                        a[i] = row[i]
        return [(eq, hop, *a) for (eq, hop), a in acc.items()]

    def hb_rows(self, run_id, after):
        self._chk()
        self._log("hb_rows")
        return [(r["equipment_id"], r["hop_id"], r["ingested_ts"], r["received"], r["expected_interval_s"], r["hb_kind"],
                 r.get("hop_kind"), r["event"]) for r in self._rows(self.hb, run_id)
                if after is None or r["ingested_ts"] > after]

    def stage_summary(self, run_id, until):
        self._chk()
        acc = {}
        for r in self._rows(self.tr, run_id):
            if r["ingested_ts"] <= until:
                acc[r["equipment_id"]] = max(acc.get(r["equipment_id"], r["ingested_ts"]), r["ingested_ts"])
        return list(acc.items())

    def stage_rows(self, run_id, after):
        self._chk()
        self._log("stage_rows")
        return list({(r["equipment_id"], r["ingested_ts"]) for r in self._rows(self.tr, run_id)
                     if after is None or r["ingested_ts"] > after})

    def count_alerts(self, run_id, since):
        self._chk()
        return sum(1 for a in self.alert_rows if a["run_id"] == run_id and a["at_ts"] >= since)

    def last_alert_states(self, run_id):
        self._chk()
        last = {}
        for a in sorted((a for a in self.alert_rows if a["run_id"] == run_id), key=lambda a: (a["at_ts"], a["alert_id"])):
            g = _msg_group(a["message"]) if a["hop_id"] == "VALUE" else None  # PgRepo: message 맨 앞 "group"(0.3.0)
            last[(a["equipment_id"], a["hop_id"], g)] = {**a, "group": g}
        keys = ("equipment_id", "hop_id", "from_state", "to_state", "at_ts", "message", "group")
        return [{k: a[k] for k in keys} for a in last.values()]

    def alerts(self, run_id, eq, since, until, limit):
        self._chk()
        rows = [a for a in self.alert_rows if a["run_id"] == run_id and (eq is None or a["equipment_id"] == eq)
                and (since is None or a["at_ts"] >= since) and (until is None or a["at_ts"] <= until)]
        rows.sort(key=lambda a: (a["at_ts"], a["alert_id"]), reverse=True)
        keys = ("alert_id", "equipment_id", "hop_id", "from_state", "to_state", "at_ts", "message")
        return [{k: a[k] for k in keys} for a in rows[:limit]]

    def logs(self, run_id, eq, source, level, q, limit):
        """PgRepo.logs와 같은 규칙(소스별 필터·시각 역순·limit+1)을 파이썬으로. 문장 모양만 단순화."""
        self._chk()
        parts = []
        for src, rows in (("trace", self._rows(self.tr, run_id, eq)), ("heartbeat", self._rows(self.hb, run_id, eq))):
            if source not in (None, src):
                continue
            out = []
            for r in rows:
                spooled = r.get("spooled") is True
                lv = "warn" if src == "trace" and spooled else "info"
                text = (f"{r['equipment_id']} · 웨이퍼 {r.get('wafer_id', '-')} · {r.get('sensor_name', 'SVID')}({r['svid']}) 수집"
                        + (" · 스풀 재전송" if spooled else "")) if src == "trace" else \
                    f"{r['equipment_id']} · {r['hop_id']} 구간 생존 신호 수신"
                detail = ({"svid": r["svid"], "value": r["value"], **({"spooled": True, "spool_delay_s": r.get("spool_delay_s")}
                                                                      if spooled else {})}
                          if src == "trace" else {"hb_kind": r["hb_kind"]})
                out.append({"ts": r["received"], "source": src, "equipment_id": r["equipment_id"],
                            "hop_id": r.get("hop_id"), "wafer_id": r.get("wafer_id") if src == "trace" else None,
                            "level": lv, "text": text, "detail": detail})
            parts.append(out)
        if source in (None, "alert"):
            out = []
            for a in self.alert_rows:
                if a["run_id"] != run_id or (eq and a["equipment_id"] != eq):
                    continue
                lv = "alarm" if a["to_state"] in ("down", "anomaly") else "warn" if a["to_state"] == "delayed" else "info"
                out.append({"ts": a["at_ts"], "source": "alert", "equipment_id": a["equipment_id"],
                            "hop_id": None if a["hop_id"] == "VALUE" else a["hop_id"], "wafer_id": None, "level": lv,
                            "text": a["message"], "detail": {"from_state": a["from_state"], "to_state": a["to_state"]}})
            out.sort(key=lambda x: x["ts"], reverse=True)
            parts.append(out)
        parts = [[x for x in p if (level is None or x["level"] == level) and (not q or q.lower() in x["text"].lower())]
                 for p in parts]
        parts = [sorted(p, key=lambda x: x["ts"], reverse=True)[:limit + 1] for p in parts]
        return merge_logs(parts, limit)
