"""저장소 접근 — PostgreSQL(bronze·ops). 테이블은 app/platform/data/postgres/V1__init.sql(트레이서 DDL 그대로).

서비스·판정 코드는 ``Repo`` 모양에만 기대고, 테스트는 ``tests/fakes.py``의 메모리 구현을 쓴다(외부 의존 가짜).
쓰기는 두 가지뿐이다: 적재 Job(``loader``)의 Bronze 추가(ON CONFLICT DO NOTHING — 멱등)와 상태 전이 알람(ops.alert).
ops.alert는 적재 Job과 판정 루프(``judge_loop``, W1-P3-06)가 쓴다. HTTP 조회 API는 DB에 쓰지 않는다
(POST /sql은 fmc_ro 읽기 전용 접속 — ``sql_exec``, PUT /preprocess/config는 메모리·파일).

출처(J-6 복사 후 수정): 산출물/services/fmc-tracer/src/fmc_tracer/db.py — ``load``(INSERT 문)·``add_alert``·``reset_run``.
수정: 조회 함수는 새로 썼다(구간별 관측 행·trace 적재 시각·DEP 단계 값·알람 목록). 접속은 호출마다 짧게 연다.
W1-P3-06 K(폴링 성능): 조회는 작은 연결 풀(FMC_PG_POOL_MAX, 기본 4)로만 — 화면 폴링이 겹쳐도 PostgreSQL에서 동시에 도는
fmc-data 쿼리는 풀 크기를 넘지 않는다(J 검증: 45개가 겹쳐 OOM). 연결마다 statement_timeout(FMC_PG_STATEMENT_TIMEOUT_MS)·
application_name=fmc-data(pg_stat_activity에서 구분). 경로 판정 입력은 path_store가 새 행만 읽는다(hb_rows·stage_rows).
"""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Protocol

from .path_engine import HopSeries, PathInput

HB_KIND_TO_HOP_KIND = {"equipment_alive": "equipment", "linktest": "link", "collector_alive": "collector"}
# heartbeat 발생 시각 — 테이블 열이 없어 원본 레코드(record->>'event_ts', 계약 형식 2026-11-28T01:02:03.456Z)에서 꺼낸다.
# 날짜 모양이 아니면 NULL(형 변환 오류로 조회 전체가 실패하지 않게). 늦게 도착(수신 지연) 판정용(FMC-F001-AC1 보충).
# 확인(R-4): PostgreSQL 문서 9.16 ``->>``(jsonb 필드를 text로), 8.5.1.1 ISO 8601 입력을 timestamptz로 형 변환.
HB_EVENT_TS = ("CASE WHEN record->>'event_ts' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ]' "
               "THEN (record->>'event_ts')::timestamptz END")


class UpstreamError(RuntimeError):
    """DB를 쓸 수 없음 → 503 UPSTREAM_ERROR."""


class Repo(Protocol):
    def ping(self) -> None: ...
    def latest_run_id(self) -> str | None: ...
    def run_anchor(self, run_id: str) -> datetime | None: ...
    def max_ingested(self, run_id: str) -> datetime | None: ...
    def equipment_ids(self, run_id: str) -> list[str]: ...
    def path_input(self, run_id: str, equipment_id: str, start: datetime, as_of: datetime) -> PathInput | None: ...
    def value_rows(self, run_id: str, equipment_id: str, step_id: str, as_of: datetime,
                   rx_from: datetime | None = None) -> list[tuple]: ...
    def has_equipment(self, run_id: str, equipment_id: str) -> bool: ...
    def alerts(self, run_id: str, equipment_id: str | None, since: datetime | None, until: datetime | None,
               limit: int) -> list[dict]: ...
    def insert_alerts(self, run_id: str, rows: list[dict]) -> None: ...
    # ---- W1-P3-06 모니터링 재설계 ----
    def latest_trace(self, run_id: str, as_of: datetime, start: datetime) -> dict[str, dict]: ...
    def wafers(self, run_id: str, equipment_id: str, svid: int, rx_from: datetime, rx_to: datetime, n: int,
               newest: bool) -> list[dict]: ...
    def wafer_points(self, run_id: str, equipment_id: str, svid: int, wafer_ids: list[str], rx_from: datetime,
                     rx_to: datetime) -> list[tuple]: ...
    def step_bounds(self, run_id: str, equipment_id: str, wafer_ids: list[str], rx_from: datetime,
                    rx_to: datetime) -> list[tuple]: ...
    def sensor_list(self, run_id: str, equipment_id: str, rx_from: datetime, rx_to: datetime) -> list[tuple]: ...
    def sampling(self, run_id: str, equipment_id: str, rx_from: datetime, rx_to: datetime) -> list[tuple]: ...
    def count_alerts(self, run_id: str, since: datetime) -> int: ...
    def last_alert_states(self, run_id: str) -> list[dict]: ...
    # ---- W1-P3-06 K 폴링 성능(path_store가 새 행만 읽는다) ----
    def hb_summary(self, run_id: str, until: datetime) -> list[tuple]: ...
    def hb_rows(self, run_id: str, after: datetime | None) -> list[tuple]: ...
    def stage_summary(self, run_id: str, until: datetime) -> list[tuple]: ...
    def stage_rows(self, run_id: str, after: datetime | None) -> list[tuple]: ...
    def latest_samples(self, run_id: str, equipment_id: str, rx_from: datetime, as_of: datetime) -> list[tuple]: ...


def hop_kind_of(hb_kind: str, record_kind: str | None) -> str:
    return record_kind or HB_KIND_TO_HOP_KIND.get(hb_kind, "equipment")


class PgRepo:
    """조회·알람 쓰기는 연결 풀(최대 pool_max, autocommit, 끊긴 연결은 버리고 다음에 새로)로. 적재 Job 쓰기(load·reset_run)는
    호출마다 트랜잭션 연결(Job 프로세스 전용). 연결 옵션: statement_timeout(문장 제한)·application_name=fmc-data.
    확인(R-4): psycopg 3 ``connect(conninfo, **kwargs)``의 kwargs는 libpq 접속 매개변수로 합쳐진다(psycopg 문서 Connection.connect),
    libpq ``options``(-c 설정=값)·``application_name``(PostgreSQL 문서 libpq-connect 34.1.2), statement_timeout(runtime-config-client).
    autocommit 연결의 ``transaction()``은 BEGIN…COMMIT 블록(psycopg 문서 Transactions management)."""

    def __init__(self, dsn: str, connect_timeout_s: int = 3, pool_max: int = 4, statement_timeout_ms: int = 5000):
        self.dsn, self.timeout = dsn, connect_timeout_s
        self.pool_max, self.stmt_ms = max(1, pool_max), max(0, statement_timeout_ms)
        self._slots = threading.BoundedSemaphore(self.pool_max)
        self._idle: list = []
        self._idle_lock = threading.Lock()
        self._wait_s = self.stmt_ms / 1000 + self.timeout + 5  # 앞 사람들이 다 제한 시간까지 걸려도 기다릴 만큼

    def _conn(self, autocommit: bool = True):
        import psycopg

        kw = {"application_name": "fmc-data"}
        if self.stmt_ms:
            kw["options"] = f"-c statement_timeout={self.stmt_ms}"
        try:
            return psycopg.connect(self.dsn, connect_timeout=self.timeout, autocommit=autocommit, **kw)
        except psycopg.Error as e:
            raise UpstreamError(f"PostgreSQL 접속 실패: {type(e).__name__}") from e

    @contextmanager
    def _pooled(self):
        """풀에서 연결 하나를 빌린다. 풀이 다 쓰이고 있으면 기다린다(대기 초과면 503)."""
        if not self._slots.acquire(timeout=self._wait_s):
            raise UpstreamError("PostgreSQL 연결 대기 초과(풀 가득)")
        c = None
        try:
            with self._idle_lock:
                while self._idle and c is None:
                    c = self._idle.pop()
                    if c.closed:
                        c = None
            if c is None:
                c = self._conn()
            yield c
        finally:
            if c is not None and not c.closed and not c.broken:
                with self._idle_lock:
                    self._idle.append(c)
            self._slots.release()

    def _q(self, sql: str, args: tuple = ()) -> list[tuple]:
        import psycopg

        with self._pooled() as c:
            try:
                return c.execute(sql, args).fetchall()
            except psycopg.Error as e:
                if c.broken and not c.closed:
                    c.close()
                raise UpstreamError(f"PostgreSQL 조회 실패: {type(e).__name__}") from e

    # ---- 조회 ----
    def ping(self) -> None:
        self._q("SELECT 1 FROM bronze.heartbeat LIMIT 1")

    def latest_run_id(self) -> str | None:
        r = self._q("SELECT run_id FROM bronze.heartbeat GROUP BY run_id ORDER BY max(ingested_ts) DESC LIMIT 1")
        return r[0][0] if r else None

    def run_anchor(self, run_id: str) -> datetime | None:
        r = self._q("""SELECT least((SELECT min(ingested_ts) FROM bronze.heartbeat WHERE run_id = %s),
                                    (SELECT min(ingested_ts) FROM bronze.trace WHERE run_id = %s))""", (run_id, run_id))
        return r[0][0] if r else None

    def max_ingested(self, run_id: str) -> datetime | None:
        r = self._q("""SELECT greatest((SELECT max(ingested_ts) FROM bronze.heartbeat WHERE run_id = %s),
                                       (SELECT max(ingested_ts) FROM bronze.trace WHERE run_id = %s))""", (run_id, run_id))
        return r[0][0] if r else None

    def equipment_ids(self, run_id: str) -> list[str]:
        return [r[0] for r in self._q(
            "SELECT DISTINCT equipment_id FROM bronze.heartbeat WHERE run_id = %s ORDER BY 1", (run_id,))]

    def has_equipment(self, run_id: str, equipment_id: str) -> bool:
        return bool(self._q("""SELECT 1 WHERE EXISTS (SELECT 1 FROM bronze.heartbeat WHERE run_id = %s AND equipment_id = %s)
                               OR EXISTS (SELECT 1 FROM bronze.trace WHERE run_id = %s AND equipment_id = %s)""",
                            (run_id, equipment_id, run_id, equipment_id)))

    def path_input(self, run_id: str, equipment_id: str, start: datetime, as_of: datetime) -> PathInput | None:
        topo = self._q("""SELECT hop_id, max(hb_kind), max(record->>'hop_kind') FROM bronze.heartbeat
                          WHERE run_id = %s AND equipment_id = %s GROUP BY hop_id""", (run_id, equipment_id))
        if not topo:
            return None
        anchor = self.run_anchor(run_id)
        # 창 안 행 + 창 시작 전까지의 요약 1행(구간별 최대 수신 시각) — 판정 창 밖 이력을 다 읽지 않는다.
        # 창 안 행은 발생 시각(record.event_ts)도 읽는다 — 늦게 도착(수신 지연) 판정(FMC-F001-AC1 보충). 요약 행은 NULL
        rows = self._q(f"""SELECT hop_id, ingested_ts, received_ts, expected_interval_s, {HB_EVENT_TS} FROM bronze.heartbeat
                          WHERE run_id = %s AND equipment_id = %s AND ingested_ts > %s AND ingested_ts <= %s
                          UNION ALL
                          SELECT hop_id, max(ingested_ts), max(received_ts), max(expected_interval_s), NULL::timestamptz
                          FROM bronze.heartbeat
                          WHERE run_id = %s AND equipment_id = %s AND ingested_ts <= %s GROUP BY hop_id""",
                       (run_id, equipment_id, start, as_of, run_id, equipment_id, min(start, as_of)))
        by_hop: dict[str, list] = {h: [] for h, *_ in topo}
        for hop, ing, rcv, exp, evt in rows:
            by_hop.setdefault(hop, []).append((ing, rcv, float(exp), evt))
        stage = [r[0] for r in self._q(
            """SELECT DISTINCT ingested_ts FROM bronze.trace
               WHERE run_id = %s AND equipment_id = %s AND ingested_ts > %s AND ingested_ts <= %s
               UNION SELECT max(ingested_ts) FROM bronze.trace
               WHERE run_id = %s AND equipment_id = %s AND ingested_ts <= %s""",
            (run_id, equipment_id, start, as_of, run_id, equipment_id, min(start, as_of))) if r[0] is not None]
        hops = [HopSeries(h, hop_kind_of(hb, rk), by_hop.get(h, [])) for h, hb, rk in topo]
        return PathInput(equipment_id, hops, sorted(stage), anchor or start)

    def value_rows(self, run_id: str, equipment_id: str, step_id: str, as_of: datetime,
                   rx_from: datetime | None = None) -> list[tuple]:
        """(wafer_id, chamber_id, wafers_since_clean, svid, value, event_ts) — 그 단계 표본, 판정 시각까지 적재된 것.
        rx_from: 판정 루프용 — 수신 시각이 이보다 뒤인 것만(인덱스 equipment_id·received_ts를 탄다)."""
        extra, args = "", [run_id, equipment_id, step_id, as_of]
        if rx_from is not None:
            extra = " AND received_ts > %s"
            args.append(rx_from)
        return self._q(f"""SELECT record->>'wafer_id', record->>'chamber_id', (record->>'wafers_since_clean')::int,
                                 svid, value, event_ts
                          FROM bronze.trace
                          WHERE run_id = %s AND equipment_id = %s AND record->>'step_id' = %s
                            AND ingested_ts <= %s AND value IS NOT NULL AND record->>'wafer_id' IS NOT NULL{extra}
                          ORDER BY event_ts, svid""", tuple(args))

    # ---- W1-P3-06 모니터링 재설계 조회 ----
    # 모두 수신 시각 창(rx_from~rx_to)을 걸어 인덱스 trace_eq_recv(equipment_id, received_ts)를 탄다 — 실시간 실행이 길어져도
    # 조회량이 창 크기에만 비례한다. 판정 시각 이후 적재분은 ingested_ts로 뺀다(끝난 재생을 data 시계로 볼 때와 같게).
    def latest_trace(self, run_id: str, as_of: datetime, start: datetime,
                     equipment_ids: list[str] | None = None) -> dict[str, dict]:
        """설비별 가장 최근 trace 1행 → {received_ts, lot_id, wafer_id, recipe_id, step_id, chamber_id}.
        equipment_ids를 주면(W1-P3-06 K) 설비마다 인덱스 trace_eq_recv(equipment_id, received_ts)를 뒤에서 1행만 읽는다
        (LATERAL … ORDER BY received_ts DESC LIMIT 1 — 창 전체 DISTINCT ON 정렬 0.3초 → 수 ms). 뜻은 같다(동점이면 아무 행)."""
        keys = ("received_ts", "lot_id", "wafer_id", "recipe_id", "step_id", "chamber_id")
        if equipment_ids is not None:
            rows = self._q("""SELECT e.eq, l.* FROM unnest(%s::text[]) AS e(eq) CROSS JOIN LATERAL (
                                  SELECT received_ts, record->>'lot_id', record->>'wafer_id', record->>'recipe_id',
                                         record->>'step_id', record->>'chamber_id'
                                  FROM bronze.trace
                                  WHERE equipment_id = e.eq AND run_id = %s AND received_ts > %s AND received_ts <= %s
                                    AND ingested_ts <= %s
                                  ORDER BY received_ts DESC LIMIT 1) AS l""",
                           (list(equipment_ids), run_id, start, as_of, as_of))
            return {r[0]: dict(zip(keys, r[1:])) for r in rows}
        rows = self._q("""SELECT DISTINCT ON (equipment_id) equipment_id, received_ts, record->>'lot_id', record->>'wafer_id',
                                 record->>'recipe_id', record->>'step_id', record->>'chamber_id'
                          FROM bronze.trace
                          WHERE run_id = %s AND received_ts > %s AND received_ts <= %s AND ingested_ts <= %s
                          ORDER BY equipment_id, received_ts DESC""", (run_id, start, as_of, as_of))
        return {r[0]: dict(zip(keys, r[1:])) for r in rows}

    def latest_samples(self, run_id, equipment_id, rx_from, as_of) -> list[tuple]:
        """(svid, value, event_ts, sensor_name, unit, step_id, wafer_id, wafers_since_clean) — 센서마다 가장 최근 표본 1행
        (수신 시각 창 안, 인덱스 trace_eq_recv). 장비 스냅숏(W1-P3-06 K)용."""
        return self._q("""SELECT DISTINCT ON (svid) svid, value, event_ts, record->>'sensor_name', record->>'unit',
                                 record->>'step_id', record->>'wafer_id', (record->>'wafers_since_clean')::int
                          FROM bronze.trace
                          WHERE equipment_id = %s AND run_id = %s AND received_ts > %s AND received_ts <= %s
                            AND ingested_ts <= %s
                          ORDER BY svid, event_ts DESC""", (equipment_id, run_id, rx_from, as_of, as_of))

    # ---- W1-P3-06 K: 경로 판정 입력을 새 행만 읽기(path_store). 모두 (run_id, ingested_ts) 인덱스 범위(V2 hb_run_ingest·
    #      trace_run_ingest) — 실행 전체를 훑지 않는다(처음·다시 맞춤 때만 판정 창 크기) ----
    def hb_summary(self, run_id, until) -> list[tuple]:
        """(설비, 구간, max 적재, max 수신, max 기대 주기, max hb_kind, max hop_kind) — 적재 시각 ≤ until 행 요약."""
        return self._q("""SELECT equipment_id, hop_id, max(ingested_ts), max(received_ts), max(expected_interval_s),
                                 max(hb_kind), max(record->>'hop_kind')
                          FROM bronze.heartbeat WHERE run_id = %s AND ingested_ts <= %s GROUP BY 1, 2""", (run_id, until))

    def hb_rows(self, run_id, after) -> list[tuple]:
        """(설비, 구간, 적재, 수신, 기대 주기, hb_kind, hop_kind, 발생 시각) — 적재 시각 > after(None이면 전부)."""
        if after is None:
            return self._q(f"""SELECT equipment_id, hop_id, ingested_ts, received_ts, expected_interval_s, hb_kind,
                                     record->>'hop_kind', {HB_EVENT_TS} FROM bronze.heartbeat WHERE run_id = %s""",
                           (run_id,))
        return self._q(f"""SELECT equipment_id, hop_id, ingested_ts, received_ts, expected_interval_s, hb_kind,
                                 record->>'hop_kind', {HB_EVENT_TS} FROM bronze.heartbeat
                           WHERE run_id = %s AND ingested_ts > %s""", (run_id, after))

    def stage_summary(self, run_id, until) -> list[tuple]:
        """(설비, max 적재) — trace 적재 시각 ≤ until."""
        return self._q("""SELECT equipment_id, max(ingested_ts) FROM bronze.trace
                          WHERE run_id = %s AND ingested_ts <= %s GROUP BY 1""", (run_id, until))

    def stage_rows(self, run_id, after) -> list[tuple]:
        """(설비, 적재 시각) 중복 없이 — trace 적재 시각 > after(None이면 전부). Bronze 단계 생존 관측."""
        if after is None:
            return self._q("SELECT DISTINCT equipment_id, ingested_ts FROM bronze.trace WHERE run_id = %s", (run_id,))
        return self._q("""SELECT DISTINCT equipment_id, ingested_ts FROM bronze.trace
                          WHERE run_id = %s AND ingested_ts > %s""", (run_id, after))

    def wafers(self, run_id, equipment_id, svid, rx_from, rx_to, n, newest) -> list[dict]:
        """그 센서 표본이 있는 웨이퍼(시각 오름차순). newest=True면 마지막 n매, False면 처음 n매.
        n_rows = 그 센서 행 수(W1-P3-06 O: 요약값 캐시 키 — 늦게 도착한 표본(스풀 재전송)이 있으면 바뀐다)."""
        rows = self._q(f"""SELECT record->>'wafer_id', min(event_ts), max(event_ts), max(record->>'lot_id'),
                                  max(record->>'chamber_id'), max((record->>'wafers_since_clean')::int), count(*)
                           FROM bronze.trace
                           WHERE run_id = %s AND equipment_id = %s AND svid = %s AND received_ts > %s
                             AND received_ts <= %s AND ingested_ts <= %s AND record->>'wafer_id' IS NOT NULL
                           GROUP BY 1 ORDER BY 2 {'DESC' if newest else 'ASC'} LIMIT %s""",
                       (run_id, equipment_id, svid, rx_from, rx_to, rx_to, n))
        keys = ("wafer_id", "first_ts", "last_ts", "lot_id", "chamber_id", "since", "n_rows")
        out = [dict(zip(keys, r)) for r in rows]
        return sorted(out, key=lambda w: w["first_ts"])

    def wafer_points(self, run_id, equipment_id, svid, wafer_ids, rx_from, rx_to) -> list[tuple]:
        """(wafer_id, step_id, event_ts, value, sensor_name, unit) — 값이 없는 행(결측)도 포함."""
        if not wafer_ids:
            return []
        return self._q("""SELECT record->>'wafer_id', record->>'step_id', event_ts, value, record->>'sensor_name', record->>'unit'
                          FROM bronze.trace
                          WHERE run_id = %s AND equipment_id = %s AND svid = %s AND record->>'wafer_id' = ANY(%s)
                            AND received_ts > %s AND received_ts <= %s AND ingested_ts <= %s
                          ORDER BY event_ts""", (run_id, equipment_id, svid, list(wafer_ids), rx_from, rx_to, rx_to))

    def step_bounds(self, run_id, equipment_id, wafer_ids, rx_from, rx_to) -> list[tuple]:
        """(wafer_id, step_id, 시작, 끝) — 그 웨이퍼 모든 센서 기준(Step 시작 = 안정화 구간의 기준)."""
        if not wafer_ids:
            return []
        return self._q("""SELECT record->>'wafer_id', record->>'step_id', min(event_ts), max(event_ts)
                          FROM bronze.trace
                          WHERE run_id = %s AND equipment_id = %s AND record->>'wafer_id' = ANY(%s)
                            AND received_ts > %s AND received_ts <= %s AND ingested_ts <= %s
                          GROUP BY 1, 2 ORDER BY 3""", (run_id, equipment_id, list(wafer_ids), rx_from, rx_to, rx_to))

    def sensor_list(self, run_id, equipment_id, rx_from, rx_to) -> list[tuple]:
        """(svid, sensor_name, unit) — 창 안에 표본이 있는 센서."""
        return self._q("""SELECT svid, max(record->>'sensor_name'), max(record->>'unit') FROM bronze.trace
                          WHERE run_id = %s AND equipment_id = %s AND received_ts > %s AND received_ts <= %s
                            AND ingested_ts <= %s
                          GROUP BY svid ORDER BY svid""", (run_id, equipment_id, rx_from, rx_to, rx_to))

    def sampling(self, run_id, equipment_id, rx_from, rx_to) -> list[tuple]:
        """(svid, wafer_id, step_id, 표본 수, 첫 시각, 끝 시각) — 창 안 (웨이퍼, Step)마다 센서별 샘플링 주기 계산용."""
        return self._q("""SELECT svid, record->>'wafer_id', record->>'step_id', count(*), min(event_ts), max(event_ts)
                          FROM bronze.trace
                          WHERE run_id = %s AND equipment_id = %s AND record->>'wafer_id' IS NOT NULL
                            AND received_ts > %s AND received_ts <= %s AND ingested_ts <= %s
                          GROUP BY 1, 2, 3""", (run_id, equipment_id, rx_from, rx_to, rx_to))

    def count_alerts(self, run_id: str, since: datetime) -> int:
        return int(self._q("SELECT count(*) FROM ops.alert WHERE run_id = %s AND at_ts >= %s", (run_id, since))[0][0])

    def last_alert_states(self, run_id: str) -> list[dict]:
        """(설비, 구간)마다 마지막 알람 행 — 루프 재시작 때 상태 복원, 값 이상 상태(hop_id=VALUE) 조회.
        W1-P3-06 Q: 값 이상 행은 (설비, VALUE, 계통)마다 마지막 행. 계통 = message JSON 맨 앞 "group"(alerts.value_alert_row)을
        정규식으로 꺼낸다(jsonb 변환은 JSON 아닌 경로 문장에서 실패하므로 쓰지 않음). 0.2.0 행은 group = NULL로 한 묶음 —
        alerts.value_states가 대표 센서 계통으로 본다.
        확인(R-4): PostgreSQL 문서 9.7.3 ``substring(string from pattern)`` — 괄호가 있으면 첫 괄호 부분을 돌려준다."""
        rows = self._q("""SELECT DISTINCT ON (equipment_id, hop_id, grp) equipment_id, hop_id, from_state, to_state, at_ts,
                                 message, grp
                          FROM (SELECT equipment_id, hop_id, from_state, to_state, at_ts, message, alert_id,
                                       CASE WHEN hop_id = 'VALUE' THEN substring(message from '"group": *"([a-z]+)"') END AS grp
                                FROM ops.alert WHERE run_id = %s) a
                          ORDER BY equipment_id, hop_id, grp, at_ts DESC, alert_id DESC""", (run_id,))
        keys = ("equipment_id", "hop_id", "from_state", "to_state", "at_ts", "message", "group")
        return [dict(zip(keys, r)) for r in rows]

    def alerts(self, run_id, equipment_id, since, until, limit) -> list[dict]:
        cond, args = ["run_id = %s"], [run_id]
        if equipment_id:
            cond.append("equipment_id = %s")
            args.append(equipment_id)
        if since:
            cond.append("at_ts >= %s")
            args.append(since)
        if until:
            cond.append("at_ts <= %s")
            args.append(until)
        args.append(limit)
        rows = self._q(f"""SELECT alert_id, equipment_id, hop_id, from_state, to_state, at_ts, message FROM ops.alert
                           WHERE {' AND '.join(cond)} ORDER BY at_ts DESC, alert_id DESC LIMIT %s""", tuple(args))
        keys = ("alert_id", "equipment_id", "hop_id", "from_state", "to_state", "at_ts", "message")
        return [dict(zip(keys, r)) for r in rows]

    # ---- 쓰기(적재 Job 전용) ----
    def insert_alerts(self, run_id: str, rows: list[dict]) -> None:
        if not rows:
            return
        with self._pooled() as c, c.transaction(), c.cursor() as cur:  # 판정 루프 쓰기도 풀 안에서(동시 연결 상한)
            for r in rows:
                cur.execute("""INSERT INTO ops.alert (run_id, at_ts, equipment_id, hop_id, from_state, to_state, message)
                               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                            (run_id, r["at_ts"], r["equipment_id"], r["hop_id"], r["from_state"], r["to_state"],
                             r["message"]))

    def load(self, records: list[dict], ingested_ts: datetime, run_id: str) -> tuple[int, int]:
        """Bronze 추가(멱등). (새로 들어간 건수, 중복이라 무시한 건수). event는 테이블이 없어 건너뛴다(G-2)."""
        inserted = 0
        with self._conn(autocommit=False) as c, c.cursor() as cur:
            for r in records:
                if r["record_type"] == "trace":
                    cur.execute(
                        """INSERT INTO bronze.trace
                           (collect_id, equipment_id, svid, value, event_ts, received_ts, ingested_ts, run_id, record)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, collect_id) DO NOTHING""",
                        (r["collect_id"], r["equipment_id"], r["svid"], r["value"], r["event_ts"],
                         r["received_ts"], ingested_ts, run_id, json.dumps(r, ensure_ascii=False)))
                elif r["record_type"] == "heartbeat":
                    cur.execute(
                        """INSERT INTO bronze.heartbeat
                           (collect_id, equipment_id, hop_id, hb_kind, expected_interval_s, received_ts, ingested_ts, run_id, record)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, collect_id) DO NOTHING""",
                        (r["collect_id"], r["equipment_id"], r["hop_id"], r["hb_kind"], r["expected_interval_s"],
                         r["received_ts"], ingested_ts, run_id, json.dumps(r, ensure_ascii=False)))
                else:
                    continue
                inserted += cur.rowcount
        return inserted, sum(r["record_type"] in ("trace", "heartbeat") for r in records) - inserted

    def reset_run(self, run_id: str) -> None:
        """같은 run_id의 이전 결과를 지운다(시험 재실행용). Bronze 원칙상 운영에서는 쓰지 않는다."""
        with self._conn(autocommit=False) as c, c.cursor() as cur:
            for t in ("bronze.trace", "bronze.heartbeat", "ops.alert"):
                cur.execute(f"DELETE FROM {t} WHERE run_id = %s", (run_id,))
