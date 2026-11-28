"""fmc-live — 실시간 모드 실행기: 벽시계 루프 + PostgreSQL Bronze 적재 + 시연 제어 API(기본 8090). W1-P3-06 §2·§3-2.

  FMC_PG_DSN=postgresql://postgres@127.0.0.1:15432/fmc PGPASSWORD=… uv run fmc-live --backfill-wafers 60

- 적재: bronze.trace·bronze.heartbeat에 run_id='live'로 넣는다. 칼럼·충돌 처리는 fmc-tracer db.load와 같다
  (ON CONFLICT (run_id, collect_id) DO NOTHING, record = 계약 레코드 JSON 통째, ingested_ts = 적재 시각 → Bronze 구간 생존).
- 재시작: DB에 남은 run_id='live'의 마지막 수집기 일련번호에서 이어 매기고, 백필은 마지막 수신 시각 뒤부터만 채운다.
- 보존: run_id='live' 행 중 수신 시각이 --retention-min보다 오래된 것을 1분마다 지운다(노트북 DB 크기 유지).
  Bronze '추가만' 원칙의 예외 — 시연용 run_id에만 건다(다른 run_id는 건드리지 않음).
- 비밀: 비밀번호는 FMC_PG_DSN 안이나 PGPASSWORD(libpq가 읽음)로만 받는다. 로그·응답에 DSN을 찍지 않는다(R-3).
- 스풀(W1-P3-06 I): 끊김(path:PC·LINK·COL) 동안 trace를 설비 쪽에 쌓았다가 복구 뒤 다시 보낸다(live_engine 머리말).
  기본 켜짐 — config/live.yaml spool, 또는 --spool/--no-spool(FMC_LIVE_SPOOL=1|0)이 설정보다 우선.
- HTTP: 표준 라이브러리 http.server(새 의존성 없음). 경로는 /demo/… 와 게이트웨이 접두사가 붙은 /api/demo/… 둘 다 받는다.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .contract import ms_to_ts, ts_to_ms
from .live_engine import LiveEngine, load_config

log = logging.getLogger("fmc-live")


def now_ms() -> int:
    return int(time.time() * 1000)


def _dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


# ---------------------------------------------------------------- DB
class BronzeWriter:
    """psycopg로 Bronze에 넣는다. 실패하면 레코드를 버리지 않고 다음 주기에 다시 넣는다(collect_id가 같아 중복 없음)."""

    TRACE_SQL = """INSERT INTO bronze.trace
        (collect_id, equipment_id, svid, value, event_ts, received_ts, ingested_ts, run_id, record)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, collect_id) DO NOTHING"""
    HB_SQL = """INSERT INTO bronze.heartbeat
        (collect_id, equipment_id, hop_id, hb_kind, expected_interval_s, received_ts, ingested_ts, run_id, record)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, collect_id) DO NOTHING"""
    MAX_BACKLOG = 300_000

    def __init__(self, conninfo: str, run_id: str):
        self.conninfo = conninfo
        self.run_id = run_id
        self.conn = None
        self.backlog: list[tuple[dict[str, Any], int]] = []
        self.written = {"trace": 0, "heartbeat": 0}
        self.last_ok_ms: int | None = None
        self.last_error: str | None = None

    def _connect(self):
        import psycopg  # 지연 import — 엔진 단위 테스트는 드라이버 없이 돈다

        if self.conn is None or self.conn.closed:
            self.conn = psycopg.connect(self.conninfo, autocommit=False, connect_timeout=5)
        return self.conn

    def check_schema(self) -> None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('bronze.trace') IS NOT NULL AND to_regclass('bronze.heartbeat') IS NOT NULL")
            ok = cur.fetchone()[0]
        conn.commit()
        if not ok:
            raise SystemExit("bronze.trace·bronze.heartbeat가 없다 — app/scripts/apply-schemas.sh(V1__init.sql)를 먼저 적용")

    def resume_point(self) -> tuple[dict[str, int], int | None]:
        """(장비별 마지막 수집기 일련번호, 마지막 수신 시각 ms) — run_id의 기존 행에서."""
        conn = self._connect()
        seq: dict[str, int] = {}
        last: int | None = None
        with conn.cursor() as cur:
            cur.execute(
                """SELECT equipment_id, max(split_part(collect_id, ':', 3)::bigint), max(received_ts)
                   FROM (SELECT equipment_id, collect_id, received_ts FROM bronze.trace WHERE run_id = %s
                         UNION ALL
                         SELECT equipment_id, collect_id, received_ts FROM bronze.heartbeat WHERE run_id = %s) u
                   GROUP BY equipment_id""",
                (self.run_id, self.run_id),
            )
            for eq, mx, ts in cur.fetchall():
                seq[eq] = int(mx)
                ms = int(ts.timestamp() * 1000)
                last = ms if last is None else max(last, ms)
        conn.commit()
        return seq, last

    def reset(self) -> None:
        conn = self._connect()
        with conn.cursor() as cur:
            for t in ("bronze.trace", "bronze.heartbeat"):
                cur.execute(f"DELETE FROM {t} WHERE run_id = %s", (self.run_id,))
        conn.commit()

    def write(self, records: list[dict[str, Any]], ingested_ms: int | None = None) -> bool:
        """ingested_ms가 None이면 레코드마다 수신 시각 + 0.5초(백필용), 아니면 그 시각."""
        for r in records:
            ing = ingested_ms if ingested_ms is not None else ts_to_ms(r["received_ts"]) + 500
            self.backlog.append((r, ing))
        if not self.backlog:
            return True
        try:
            conn = self._connect()
            tr, hb = [], []
            for r, ing in self.backlog:
                body = json.dumps(r, ensure_ascii=False)
                if r["record_type"] == "trace":
                    tr.append((r["collect_id"], r["equipment_id"], r["svid"], r["value"], r["event_ts"],
                               r["received_ts"], _dt(ing), self.run_id, body))
                else:
                    hb.append((r["collect_id"], r["equipment_id"], r["hop_id"], r["hb_kind"], r["expected_interval_s"],
                               r["received_ts"], _dt(ing), self.run_id, body))
            with conn.cursor() as cur:
                if tr:
                    cur.executemany(self.TRACE_SQL, tr)
                if hb:
                    cur.executemany(self.HB_SQL, hb)
            conn.commit()
            self.written["trace"] += len(tr)
            self.written["heartbeat"] += len(hb)
            self.backlog = []
            self.last_ok_ms = now_ms()
            self.last_error = None
            return True
        except Exception as e:  # DB 끊김 등 — 다음 주기에 다시
            self.last_error = type(e).__name__
            log.warning("Bronze 적재 실패(%s) — 대기 %d건, 다음 주기에 재시도", type(e).__name__, len(self.backlog))
            if len(self.backlog) > self.MAX_BACKLOG:
                del self.backlog[: len(self.backlog) - self.MAX_BACKLOG]
            try:
                if self.conn is not None:
                    self.conn.close()
            except Exception:
                pass
            self.conn = None
            return False

    def prune(self, retention_min: float) -> int:
        try:
            conn = self._connect()
            n = 0
            with conn.cursor() as cur:
                for t in ("bronze.trace", "bronze.heartbeat"):
                    cur.execute(f"DELETE FROM {t} WHERE run_id = %s AND received_ts < now() - make_interval(secs => %s)",
                                (self.run_id, float(retention_min) * 60))
                    n += cur.rowcount
            conn.commit()
            return n
        except Exception as e:
            log.warning("보존 기간 정리 실패(%s)", type(e).__name__)
            self.conn = None
            return 0


# ---------------------------------------------------------------- 실행기
class LiveRunner:
    def __init__(self, engine: LiveEngine, writer: BronzeWriter | None, tick_s: float = 1.0,
                 retention_min: float = 60.0):
        self.engine = engine
        self.writer = writer
        self.tick_s = tick_s
        self.retention_min = retention_min
        self.lock = threading.Lock()
        self.stop_evt = threading.Event()
        self.emitted = {"trace": 0, "heartbeat": 0}
        self.backfilled = {"trace": 0, "heartbeat": 0}
        self.last_tick_ms: int | None = None
        self.started_ms = now_ms()

    def _count(self, recs: list[dict[str, Any]], into: dict[str, int]) -> None:
        for r in recs:
            into[r["record_type"]] += 1

    def backfill_to(self, until_ms: int) -> None:
        """엔진 시작 시각부터 until_ms까지 15초씩 앞당겨 만든다(적재 시각 = 수신 + 0.5초)."""
        t = self.engine.now_ms
        step = self.engine.period_ms
        while t < until_ms:
            t = min(t + step, until_ms)
            with self.lock:
                recs = self.engine.advance(t)
            self._count(recs, self.backfilled)
            if self.writer:
                self.writer.write(recs, ingested_ms=None)

    def tick(self) -> list[dict[str, Any]]:
        t = now_ms()
        with self.lock:
            recs = self.engine.advance(t)
        self._count(recs, self.emitted)
        if self.writer:
            self.writer.write(recs, ingested_ms=now_ms())
        self.last_tick_ms = t
        return recs

    def loop(self) -> None:
        last_prune = 0.0
        while not self.stop_evt.is_set():
            t0 = time.monotonic()
            try:
                self.tick()
                if self.writer and time.monotonic() - last_prune >= 60:
                    n = self.writer.prune(self.retention_min)
                    last_prune = time.monotonic()
                    if n:
                        log.info("보존 기간 %s분 밖 %d행 삭제", self.retention_min, n)
            except Exception:
                log.exception("주기 처리 오류 — 계속")
            self.stop_evt.wait(max(0.0, self.tick_s - (time.monotonic() - t0)))

    def health(self) -> dict[str, Any]:
        w = self.writer
        age = None if self.last_tick_ms is None else round((now_ms() - self.last_tick_ms) / 1000, 1)
        db_ok = w is None or w.last_error is None
        return {
            "status": "ok" if (age is not None and age < 10 and db_ok) else "degraded",
            "running": not self.stop_evt.is_set(),
            "last_tick_age_s": age,
            "db": None if w is None else {"ok": db_ok, "last_error": w.last_error, "backlog": len(w.backlog),
                                          "written": dict(w.written)},
            "emitted": dict(self.emitted), "backfilled": dict(self.backfilled),
            "spool_pending": sum(len(q) for q in self.engine.spool.values()),
        }

    def state(self) -> dict[str, Any]:
        with self.lock:
            s = self.engine.state()
        return {"running": not self.stop_evt.is_set(), **s, "now": ms_to_ts(now_ms()),
                "retention_min": self.retention_min}


# ---------------------------------------------------------------- HTTP
def make_handler(runner: LiveRunner):
    class Handler(BaseHTTPRequestHandler):
        server_version = "fmc-live"

        def log_message(self, fmt, *args):  # 접근 로그는 debug로만
            log.debug("%s - %s", self.address_string(), fmt % args)

        def _path(self) -> str:
            p = self.path.split("?", 1)[0].rstrip("/")
            return p[4:] if p.startswith("/api/") else p

        def _send(self, code: int, body: dict[str, Any]) -> None:
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if n == 0:
                return {}
            obj = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("본문은 JSON 객체")
            return obj

        def do_GET(self):
            p = self._path()
            if p == "/healthz":
                return self._send(200, runner.health())
            if p == "/demo/state":
                return self._send(200, runner.state())
            self._send(404, {"code": "NOT_FOUND", "path": p})

        def do_POST(self):
            p = self._path()
            try:
                body = self._body()
            except (ValueError, json.JSONDecodeError) as e:
                return self._send(400, {"code": "BAD_REQUEST", "reason": f"JSON 본문 오류: {e}"})
            if p == "/demo/inject":
                eq, kind = body.get("equipment_id"), body.get("kind")
                if not isinstance(eq, str) or not isinstance(kind, str):
                    return self._send(400, {"code": "BAD_REQUEST", "reason": "equipment_id·kind(문자열) 필요"})
                try:
                    with runner.lock:
                        runner.engine.inject(eq, kind, now_ms())
                except ValueError as e:
                    return self._send(400, {"code": "BAD_REQUEST", "reason": str(e)})
                log.info("주입: %s %s", eq, kind)
                return self._send(200, runner.state())
            if p == "/demo/clear":
                eq, kind = body.get("equipment_id"), body.get("kind")
                if eq is not None and not isinstance(eq, str):
                    return self._send(400, {"code": "BAD_REQUEST", "reason": "equipment_id는 문자열"})
                if kind is not None and not isinstance(kind, str):
                    return self._send(400, {"code": "BAD_REQUEST", "reason": "kind는 문자열"})
                with runner.lock:
                    if eq is not None and eq not in runner.engine.eq:
                        return self._send(400, {"code": "BAD_REQUEST", "reason": f"모르는 장비: {eq}"})
                    n = runner.engine.clear(eq, kind)
                log.info("해제: %s %s (%d건)", eq or "전체", kind or "전부", n)
                return self._send(200, {**runner.state(), "cleared": n})
            self._send(404, {"code": "NOT_FOUND", "path": p})

    return Handler


def serve(runner: LiveRunner, host: str, port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(runner))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="fmc-live-http", daemon=True).start()
    return srv


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    env = os.environ.get
    ap = argparse.ArgumentParser(prog="fmc-live", description="FMC 실시간 데이터 생성기(PECVD 8대, 벽시계 15초/매) + 시연 API")
    ap.add_argument("--config", default=env("FMC_LIVE_CONFIG"), help="기본 config/live.yaml")
    ap.add_argument("--host", default=env("FMC_LIVE_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(env("FMC_LIVE_PORT", "8090")))
    ap.add_argument("--run-id", default=env("FMC_LIVE_RUN_ID", "live"))
    ap.add_argument("--backfill-wafers", type=int, default=int(env("FMC_LIVE_BACKFILL", "0")),
                    help="시작 때 장비마다 만들 과거 정상 웨이퍼 수(차트 이력, 예 60)")
    ap.add_argument("--retention-min", type=float, default=float(env("FMC_LIVE_RETENTION_MIN", "60")),
                    help="run_id 행 보존 분(이보다 오래된 수신 행 삭제)")
    ap.add_argument("--tick-s", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--reset", action="store_true", help="시작 때 run_id 행을 지움(시험용)")
    ap.add_argument("--no-db", action="store_true", help="DB 없이 생성만(시험용)")
    sp_env = env("FMC_LIVE_SPOOL")
    ap.add_argument("--spool", action=argparse.BooleanOptionalAction,
                    default=None if sp_env is None else sp_env.strip().lower() in ("1", "true", "yes", "on"),
                    help="끊김 동안 trace 스풀 켜기/끄기(FMC_LIVE_SPOOL). 주지 않으면 config의 spool(기본 켜짐)")
    ap.add_argument("--duration-s", type=float, default=None, help="이 시간 뒤 스스로 끝냄(시험용)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    writer = None
    seq: dict[str, int] = {}
    last_ms: int | None = None
    if not a.no_db:
        dsn = env("FMC_PG_DSN")
        if not dsn:
            print("FMC_PG_DSN 환경 변수가 없다(비밀번호는 PGPASSWORD 또는 DSN 안 — 명령줄에 쓰지 않는다)", file=sys.stderr)
            return 2
        writer = BronzeWriter(dsn, a.run_id)
        writer.check_schema()
        if a.reset:
            writer.reset()
            log.info("run_id=%s 기존 행 삭제(--reset)", a.run_id)
        seq, last_ms = writer.resume_point()
        if seq:
            log.info("이어 쓰기: 기존 행의 마지막 수신 %s, 일련번호 %s", ms_to_ts(last_ms) if last_ms else "-", seq)

    cfg = load_config(a.config)
    t_now = now_ms()
    period = int(float(cfg["wafer_period_s"]) * 1000)
    start = t_now - max(a.backfill_wafers, 0) * period
    if last_ms is not None:
        start = max(start, last_ms + 1000)  # 이미 있는 구간은 다시 만들지 않는다
    start = min(start, t_now)
    engine = LiveEngine(cfg, start_ms=start, initial_seq=seq, seed=a.seed, spool=a.spool)
    runner = LiveRunner(engine, writer, tick_s=a.tick_s, retention_min=a.retention_min)
    if start < t_now:
        log.info("백필: %s → 지금 (%.0f초)", ms_to_ts(start), (t_now - start) / 1000)
        runner.backfill_to(t_now)
        log.info("백필 끝: trace %d · heartbeat %d", runner.backfilled["trace"], runner.backfilled["heartbeat"])
    srv = serve(runner, a.host, a.port)
    log.info("fmc-live 시작 — http://%s:%d (/healthz, /demo/state, /demo/inject, /demo/clear), run_id=%s, 보존 %s분, "
             "스풀 %s(최대 %d건/장비, %s)", a.host, a.port, a.run_id, a.retention_min,
             "켜짐" if engine.spool_cfg["enabled"] else "꺼짐", engine.spool_cfg["max_records"], engine.spool_cfg["overflow"])

    def _stop(*_):
        runner.stop_evt.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    if a.duration_s:
        threading.Timer(a.duration_s, _stop).start()
    runner.loop()
    srv.shutdown()
    if writer:
        writer.write([], ingested_ms=now_ms())  # 남은 대기분
    log.info("끝: 생성 trace %d · heartbeat %d", runner.emitted["trace"], runner.emitted["heartbeat"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
