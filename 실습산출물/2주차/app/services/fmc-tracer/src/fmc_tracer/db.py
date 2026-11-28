"""PostgreSQL Bronze 적재와 상태·알림 기록.

원칙(FMC 책 반영 D-8·D-14)
    · Bronze는 추가만 한다. 같은 수집 건 ID(collect_id)가 다시 오면 무시한다(ON CONFLICT DO NOTHING) — 재시도·재실행 멱등.
    · 원 레코드는 JSONB로 통째 보존한다. 판정·조회에 쓰는 칼럼만 따로 뽑는다.
    · 기본 키는 (run_id, collect_id)다. run_id는 재생 한 번(시험 이름공간) — 운영에선 한 값으로 고정해 collect_id만으로 멱등이 된다.
      (첫 판은 collect_id만 키여서, 다른 run_id로 재생하면 전부 '중복'으로 무시돼 빈 결과가 났다.)
    · ingested_ts(적재 시각)는 레코드의 시각들과 따로 둔다 — BRONZE 구간의 heartbeat가 된다.

접속: 환경변수 FMC_PG_DSN (예: postgresql://fmc@127.0.0.1:55432/fmc — 로컬 시험용 컨테이너, 비밀번호 없음).
"""

from __future__ import annotations

import json
import os
from datetime import datetime

DEFAULT_DSN = "postgresql://fmc@127.0.0.1:55432/fmc"

DDL = """
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS bronze.trace (
    collect_id    text        NOT NULL,
    equipment_id  text        NOT NULL,
    svid          integer     NOT NULL,
    value         double precision,
    event_ts      timestamptz NOT NULL,
    received_ts   timestamptz NOT NULL,
    ingested_ts   timestamptz NOT NULL,
    run_id        text        NOT NULL,
    record        jsonb       NOT NULL,
    PRIMARY KEY (run_id, collect_id)
);
CREATE INDEX IF NOT EXISTS trace_eq_recv ON bronze.trace (equipment_id, received_ts);

CREATE TABLE IF NOT EXISTS bronze.heartbeat (
    collect_id          text        NOT NULL,
    equipment_id        text        NOT NULL,
    hop_id              text        NOT NULL,
    hb_kind             text        NOT NULL,
    expected_interval_s double precision NOT NULL,
    received_ts         timestamptz NOT NULL,
    ingested_ts         timestamptz NOT NULL,
    run_id              text        NOT NULL,
    record              jsonb       NOT NULL,
    PRIMARY KEY (run_id, collect_id)
);
CREATE INDEX IF NOT EXISTS hb_eq_hop_recv ON bronze.heartbeat (equipment_id, hop_id, received_ts);

CREATE TABLE IF NOT EXISTS ops.alert (
    alert_id     bigserial PRIMARY KEY,
    run_id       text        NOT NULL,
    at_ts        timestamptz NOT NULL,
    equipment_id text        NOT NULL,
    hop_id       text,
    from_state   text        NOT NULL,
    to_state     text        NOT NULL,
    message      text        NOT NULL
);
"""


def dsn() -> str:
    return os.environ.get("FMC_PG_DSN", DEFAULT_DSN)


def connect(conninfo: str | None = None):
    import psycopg  # 지연 import — 순수 판정 테스트는 드라이버 없이 돈다

    return psycopg.connect(conninfo or dsn(), autocommit=False)


def ensure_schema(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(DDL)
    conn.commit()


def reset_run(conn, run_id: str) -> None:
    """같은 run_id의 이전 결과를 지운다(시험 재실행용). Bronze 원칙상 운영에서는 쓰지 않는다."""
    with conn.cursor() as cur:
        for t in ("bronze.trace", "bronze.heartbeat", "ops.alert"):
            cur.execute(f"DELETE FROM {t} WHERE run_id = %s", (run_id,))
    conn.commit()


def load(conn, records: list[dict], ingested_ts: datetime, run_id: str) -> tuple[int, int]:
    """레코드 묶음을 Bronze에 넣는다. (새로 들어간 건수, 중복이라 무시한 건수)."""
    inserted = 0
    with conn.cursor() as cur:
        for r in records:
            if r["record_type"] == "trace":
                cur.execute(
                    """INSERT INTO bronze.trace
                       (collect_id, equipment_id, svid, value, event_ts, received_ts, ingested_ts, run_id, record)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, collect_id) DO NOTHING""",
                    (r["collect_id"], r["equipment_id"], r["svid"], r["value"], r["event_ts"],
                     r["received_ts"], ingested_ts, run_id, json.dumps(r, ensure_ascii=False)),
                )
            else:
                cur.execute(
                    """INSERT INTO bronze.heartbeat
                       (collect_id, equipment_id, hop_id, hb_kind, expected_interval_s, received_ts, ingested_ts, run_id, record)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id, collect_id) DO NOTHING""",
                    (r["collect_id"], r["equipment_id"], r["hop_id"], r["hb_kind"], r["expected_interval_s"],
                     r["received_ts"], ingested_ts, run_id, json.dumps(r, ensure_ascii=False)),
                )
            inserted += cur.rowcount
    conn.commit()
    return inserted, len(records) - inserted


def last_seen(conn, run_id: str) -> tuple[dict, dict]:
    """(heartbeat 구간별 마지막 수신 시각·기대 주기, 설비별 마지막 trace 적재 시각) — DB에서 다시 읽는다."""
    hb: dict[tuple[str, str], tuple[datetime, float]] = {}
    with conn.cursor() as cur:
        cur.execute(
            """SELECT equipment_id, hop_id, max(received_ts), max(expected_interval_s)
               FROM bronze.heartbeat WHERE run_id = %s GROUP BY equipment_id, hop_id""",
            (run_id,),
        )
        for eq, hop, ts, exp in cur.fetchall():
            hb[(eq, hop)] = (ts, exp)
        cur.execute(
            "SELECT equipment_id, max(ingested_ts) FROM bronze.trace WHERE run_id = %s GROUP BY equipment_id",
            (run_id,),
        )
        bronze = {eq: ts for eq, ts in cur.fetchall()}
    return hb, bronze


def add_alert(conn, run_id: str, at_ts: datetime, eq: str, hop: str | None, frm: str, to: str, msg: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO ops.alert (run_id, at_ts, equipment_id, hop_id, from_state, to_state, message)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (run_id, at_ts, eq, hop, frm, to, msg),
        )
    conn.commit()
