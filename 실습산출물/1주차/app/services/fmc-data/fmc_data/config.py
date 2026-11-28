"""환경 변수 설정. 비밀 값은 FMC_PG_DSN 한 곳에만 들어올 수 있고(K8s Secret → 환경 변수, R-3) 로그에는 public_dict만 쓴다.

| 변수 | 기본값 | 뜻 |
|---|---|---|
| FMC_PG_DSN | postgresql://fmc@127.0.0.1:55432/fmc | PostgreSQL 접속(로컬 시험 컨테이너, 비밀번호 없음 — 트레이서와 같은 기본값) |
| FMC_PG_CONNECT_TIMEOUT_S | 3 | 접속 제한 시간(초). 넘으면 503 UPSTREAM_ERROR |
| FMC_DATA_PORT | 8082 | 수신 포트(계약 servers: fmc-data.fmc-app.svc.cluster.local:8082) |
| FMC_CLOCK | wall | 판정 시각. wall = 서버 현재 시각, data = 그 실행의 마지막 적재 시각(max ingested_ts — 끝난 재생을 볼 때) |
| FMC_STEP_S | 5 | 적재·판정 주기(초). 되튐 방지(연속 2회)를 이 간격으로 센다. Bronze 단계의 기대 주기이기도 하다 |
| FMC_JUDGE_WINDOW_S | 3600 | 판정 시각에서 몇 초 전부터 상태를 다시 계산하나(되튐 방지·보정 ② 이력) |
| FMC_DELAYED_X · FMC_DOWN_X · FMC_RECOVER_K | 2 · 5 · 2 | FMC-F001-AC1·AC3 |
| FMC_LATENCY_N | 5 | 늦게 도착 판정(FMC-F001-AC1 보충, 2026-11-28): 구간의 수신 지연(received_ts − event_ts)을 최근 몇 건의 중앙값으로 보나. 계약 latency_s도 이 중앙값 |
| FMC_LATENCY_X | 1.0 | (최근 N건 중앙값 − 기준 지연) > 기대 주기 × 이 값이면 ok → delayed(끊김으로는 올리지 않음). 0 = 늦게 도착 판정 끔 |
| FMC_LATENCY_BASELINE | 1 | 1이면 기준 지연(판정 창 안 그 구간 'N건 중앙값'의 최소값 — 장비 시계 오차 같은 일정한 차이)을 빼고 비교. 0이면 중앙값 그대로 |
| FMC_STAGE_HOP | BRONZE | 수집기 뒤 단계 이름(빈 값이면 Bronze 단계 판정 끔) |
| FMC_VALUE_STEP | DEP | 값 판정에 쓰는 레시피 단계(웨이퍼마다 이 단계 평균) |
| FMC_VALUE_MIN_SAMPLES | 6 | 센서 하나의 단계 표본이 이보다 적으면 그 웨이퍼는 판정하지 않음(끊김으로 빠진 웨이퍼) |
| FMC_BASELINE_WAFERS | 4 | 장비 기준선을 배우는 첫 정상 웨이퍼 수(시제품 E learnBaseline, 시제품은 100매). [가정값] 샘플은 설비당 25매뿐이고 EQP-03은 수집기 끊김(A01)으로 W05~W08이 빠져, 5로 두면 5번째 정상 웨이퍼 자리에 이상 웨이퍼 W09(A06)가 들어온다 |
| FMC_RUN_RULE_N | 0 | 연속 N매 3σ 규칙(시제품 E). 0 = 끔 — 정본 AC·계약 rule 열거값에 없다 |
| FMC_LOG_LEVEL | INFO | 로그 수준 |
| FMC_RUN_ID | (없음) | run_id를 주지 않은 조회가 쓸 실행. 비우면 최신 실행(max ingested_ts) — 같은 시뮬레이션을 run_id만 바꿔 두 번 적재하면 최신이 동점이라 고정이 필요하다(W1-P4-E2E). 판정 루프는 비어 있으면 `live` |
| **W1-P3-06 추가** | | |
| FMC_JUDGE_LOOP | 0 | 1이면 벽시계 판정 루프를 켠다(경로 상태 전이·값 이상 → ops.alert). 켜면 장비 값 상태는 ops.alert에서 읽는다 |
| FMC_JUDGE_PERIOD_S | 5 | 판정 루프 주기(초). W1-P3-06 K: 15 → 5 — 값 이상이 웨이퍼 끝난 뒤 늦어도 5초 안에 판정되게(FMC-F008-AC5). 조회 API는 루프 스냅숏을 같이 쓴다 |
| FMC_JUDGE_LOOKBACK_S | 120 | 루프가 처음 돌 때(재시작 포함) 몇 초 전 웨이퍼부터 값 판정을 시작하나 |
| FMC_LOOP_BASELINE_WAFERS | 25 | 판정 루프 값 기준선 웨이퍼 수. 실데이터(fmc-live) 스모크에서 4매면 기준선 오차(σ/2)가 EWMA에 쌓여 정상 장비 3대가 오경보(57매 중 1~2건) → 10매. W1-P3-06 K: 10매도 기준선 오차 σ/√10 ≈ 0.32σ가 EWMA 한계(1.15)에 걸려 정상 운전 오경보 약 0.26 %/웨이퍼(모의 6만 매) → 25매(Lot 1개)면 0.01 %. 조회 API의 FMC_BASELINE_WAFERS(4, 샘플 25매용)와 따로 둔다 |
| FMC_LOOP_BASELINE_FROM_START | 1 | 1이면 판정 루프 기준선을 **루프가 뜬 뒤에 시작한 웨이퍼**로만 배운다(2026-11-28 실측). 0이면 예전처럼 실행 시작(run_anchor) 뒤 행으로 바로 배운다. 1인 이유: run_id `live`는 프로세스를 다시 떠도 이어지는데, fmc-live는 주입 이력을 비우고 다시 뜬다 → 지난 수명에 주입 중이던 웨이퍼가 DB에 남아 있어도 정답이 '정상'으로 보이고, value_judge.screen_wafers(중앙값 ± 4 × MAD)는 **전부 같은 쪽으로 쏠린** 드리프트를 못 걸러낸다. 그 행으로 기준선을 배우면 정상 데이터가 수십 σ로 읽힌다(실측 EQP-06 +42.8σ, 정상 장비 2대가 영구 알람·fp_rate 0.259). 대가: 재시작마다 FMC_LOOP_BASELINE_WAFERS매(기본 25매, 웨이퍼 15초면 약 6분) 동안 값 판정이 없다 — 그동안은 KPI·판정 응답의 `baseline.state`가 `learning`('기준선 학습 중 (n/25매)')이라 '정상'과 구분된다 |
| FMC_WAFER_SETTLE_S | 2 | 가장 새 웨이퍼는 마지막 DEP 표본 뒤 이만큼 지나야 '끝난 웨이퍼'로 보고 판정(W1-P3-06 K: 5 → 2, DEP 표본 간격 ≤ 1초라 2초면 끝남) |
| FMC_LIVE_URL | (없음) | fmc-live 주소(예 http://localhost:8090). 있으면 루프가 `/demo/state`로 주입 중인 값 이상을 읽어 KPI(오경보율·탐지율)의 정답으로 쓴다 |
| FMC_KPI_EVENT_WAFERS | 10 | 건 단위 탐지율(W1-P3-06 R)의 탐지 기한 — 아직 알람이 없고 해제도 안 된 주입 건은 판정 웨이퍼가 이만큼 쌓여야 '놓친 건'으로 센다. 기본 10은 FMC-F008-AC5 개정('드리프트 3종은 10매 이내 알람')의 기한. 방금 주입된 건이 바로 미탐지로 보이지 않게 한다. A05(단발)는 1매면 센다 |
| FMC_RO_DSN | (FMC_PG_DSN에서 계정만 fmc_ro로) | SQL 창 실행 접속(비밀번호 없이). 계정은 늘 fmc_ro(바꿀 수 없음) |
| FMC_RO_PASSWORD | (없음) | fmc_ro 비밀번호 — K8s Secret `fmc-ro`에서만(R-3). 로그에 쓰지 않음 |
| FMC_SQL_EXAMPLES_FILE | app/data/seed/sql_examples.json | 회색 예시 원천. 없으면 빈 목록 |
| FMC_PREPROCESS_FILE | (없음) | 전처리 설정 저장 파일(JSON). 없으면 메모리에만(재시작하면 기본값) |
| FMC_TREND_BASELINE_WAFERS | 25 | 추세 기준선(평균·σ·UCL·LCL)을 배우는 그 실행 처음 정상 웨이퍼 수. W1-P3-06 O: 10 → 25(판정 루프 FMC_LOOP_BASELINE_WAFERS와 같게), 루프 알람·주입 웨이퍼·튀는 값은 뺀다(monitor._baseline) |
| FMC_TREND_LOOKBACK_S | 3600 | 추세·TTTM이 최근 웨이퍼를 찾는 수신 시각 창(초) |
| FMC_BASELINE_SCAN_S | 3600 | 기준선 웨이퍼를 실행 시작 뒤 몇 초 안에서 찾나 |
| FMC_TTTM_WAFERS | 50 | 설비 비교에 쓰는 장비별 최근 웨이퍼 수(루프 알람·주입 웨이퍼 제외). W1-P3-06 O: 20 → 50 — 20매 평균의 잡음(σ/√20 ≈ 0.22σ)이면 정상 장비 차(최대 약 2.4σ)가 3σ를 가끔 넘는다(50매 0.14σ). 매칭 점검 규칙은 monitor._tttm_compute(세정 후 매수 보정, 나머지 장비 대비 3σ, 10매 이상) |
| FMC_TZ_OFFSET_H | 9 | '오늘 알람'의 하루 경계(UTC+9, KST), 경로 진단 문장의 '마지막 수신' 시각 표기(W1-P3-06 O) |
| **W1-P3-06 K 폴링 성능** | | |
| FMC_PG_POOL_MAX | 4 | fmc-data 조회 연결 수 상한(풀). 동시에 PostgreSQL에서 도는 fmc-data 쿼리가 이 수를 넘지 않는다(측정 때 45개가 겹쳐 OOM — J 검증) |
| FMC_PG_STATEMENT_TIMEOUT_MS | 5000 | 조회 한 문장 제한(ms, 연결 옵션 statement_timeout). 넘으면 503 UPSTREAM_ERROR |
| FMC_TTTM_TTL_S | 15 | 설비 비교(TTTM) 결과 재사용 시간(초). W1-P3-06 O: 화면 조회 5초 · TTTM 50매 다시 계산 약 0.27초(장비 8대 웨이퍼 목록 조회) — 웨이퍼 1매(15초)에 한 번만. FMC_SNAPSHOT_TTL_S가 0이면 이것도 끔 |
| FMC_SNAPSHOT_TTL_S | 5 | 장비 상태 스냅숏(경로 판정·최근 trace·값 상태) 재사용 시간(초). 판정 루프가 주기마다 새로 만들고 조회 API는 이 시간 안이면 그대로 쓴다. 0 = 끔(요청마다 계산) |
| FMC_PATH_RESYNC_S | 600 | 경로 판정 입력(메모리)을 DB에서 판정 창 전체로 다시 읽는 주기(초). 그 사이는 새 행만 읽는다 |
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_DSN = "postgresql://fmc@127.0.0.1:55432/fmc"
# app/data/seed/sql_examples.json (fmc_data → fmc-data → services → app). 이미지 안에는 없을 수 있다 → 빈 목록
DEFAULT_SQL_EXAMPLES = str(Path(__file__).resolve().parents[3] / "data" / "seed" / "sql_examples.json")


@dataclass(frozen=True)
class Settings:
    pg_dsn: str = DEFAULT_DSN
    pg_connect_timeout_s: int = 3
    port: int = 8082
    clock: str = "wall"
    step_s: float = 5.0
    judge_window_s: float = 3600.0
    delayed_x: float = 2.0
    down_x: float = 5.0
    recover_k: int = 2
    latency_n: int = 5
    latency_x: float = 1.0
    latency_baseline: bool = True
    stage_hop: str = "BRONZE"
    value_step: str = "DEP"
    value_min_samples: int = 6
    baseline_wafers: int = 4
    run_rule_n: int = 0
    log_level: str = "INFO"
    default_run_id: str = ""
    judge_loop: bool = False
    judge_period_s: float = 5.0
    judge_lookback_s: float = 120.0
    wafer_settle_s: float = 2.0
    loop_baseline_wafers: int = 25
    loop_baseline_from_start: bool = True
    live_url: str = ""
    kpi_event_wafers: int = 10
    ro_dsn: str = ""
    ro_password: str = ""
    sql_examples_file: str = ""
    preprocess_file: str = ""
    trend_baseline_wafers: int = 25
    trend_lookback_s: float = 3600.0
    baseline_scan_s: float = 3600.0
    tttm_wafers: int = 50
    tz_offset_h: float = 9.0
    pg_pool_max: int = 4
    pg_statement_timeout_ms: int = 5000
    snapshot_ttl_s: float = 5.0
    tttm_ttl_s: float = 15.0
    path_resync_s: float = 600.0

    @property
    def loop_run_id(self) -> str:
        return self.default_run_id or "live"

    def public_dict(self) -> dict:
        d = asdict(self)
        d["pg_dsn"] = _mask_dsn(self.pg_dsn)
        d["ro_dsn"] = _mask_dsn(self.ro_dsn)
        d["ro_password"] = "***" if self.ro_password else ""
        return d


def _mask_dsn(dsn: str) -> str:
    """postgresql://user:secret@host → postgresql://user:***@host (비밀 값은 로그에 쓰지 않는다)."""
    if "://" not in dsn or "@" not in dsn:
        return dsn
    scheme, rest = dsn.split("://", 1)
    cred, host = rest.rsplit("@", 1)
    if ":" in cred:
        cred = cred.split(":", 1)[0] + ":***"
    return f"{scheme}://{cred}@{host}"


def load_settings(env: dict | None = None) -> Settings:
    e = os.environ if env is None else env

    def get(name, cast, default):
        v = e.get(name)
        return default if v is None or v == "" else cast(v)

    clock = get("FMC_CLOCK", str, "wall")
    if clock not in ("wall", "data"):
        raise ValueError(f"FMC_CLOCK은 wall 또는 data: {clock!r}")
    return Settings(
        pg_dsn=get("FMC_PG_DSN", str, DEFAULT_DSN),
        pg_connect_timeout_s=get("FMC_PG_CONNECT_TIMEOUT_S", int, 3),
        port=get("FMC_DATA_PORT", int, 8082),
        clock=clock,
        step_s=get("FMC_STEP_S", float, 5.0),
        judge_window_s=get("FMC_JUDGE_WINDOW_S", float, 3600.0),
        delayed_x=get("FMC_DELAYED_X", float, 2.0),
        down_x=get("FMC_DOWN_X", float, 5.0),
        recover_k=get("FMC_RECOVER_K", int, 2),
        latency_n=max(1, get("FMC_LATENCY_N", int, 5)),
        latency_x=get("FMC_LATENCY_X", float, 1.0),
        latency_baseline=get("FMC_LATENCY_BASELINE", str, "1").strip().lower() in ("1", "true", "yes", "on"),
        stage_hop=e.get("FMC_STAGE_HOP", "BRONZE"),
        value_step=get("FMC_VALUE_STEP", str, "DEP"),
        value_min_samples=get("FMC_VALUE_MIN_SAMPLES", int, 6),
        baseline_wafers=get("FMC_BASELINE_WAFERS", int, 4),
        run_rule_n=get("FMC_RUN_RULE_N", int, 0),
        log_level=get("FMC_LOG_LEVEL", str, "INFO"),
        default_run_id=get("FMC_RUN_ID", str, ""),
        judge_loop=get("FMC_JUDGE_LOOP", str, "0").strip().lower() in ("1", "true", "yes", "on"),
        judge_period_s=get("FMC_JUDGE_PERIOD_S", float, 5.0),
        judge_lookback_s=get("FMC_JUDGE_LOOKBACK_S", float, 120.0),
        wafer_settle_s=get("FMC_WAFER_SETTLE_S", float, 2.0),
        loop_baseline_wafers=get("FMC_LOOP_BASELINE_WAFERS", int, 25),
        loop_baseline_from_start=get("FMC_LOOP_BASELINE_FROM_START", str, "1").strip().lower()
        in ("1", "true", "yes", "on"),
        live_url=get("FMC_LIVE_URL", str, "").rstrip("/"),
        kpi_event_wafers=max(1, get("FMC_KPI_EVENT_WAFERS", int, 10)),
        ro_dsn=get("FMC_RO_DSN", str, ""),
        ro_password=get("FMC_RO_PASSWORD", str, ""),
        sql_examples_file=get("FMC_SQL_EXAMPLES_FILE", str, DEFAULT_SQL_EXAMPLES),
        preprocess_file=get("FMC_PREPROCESS_FILE", str, ""),
        trend_baseline_wafers=get("FMC_TREND_BASELINE_WAFERS", int, 25),
        trend_lookback_s=get("FMC_TREND_LOOKBACK_S", float, 3600.0),
        baseline_scan_s=get("FMC_BASELINE_SCAN_S", float, 3600.0),
        tttm_wafers=get("FMC_TTTM_WAFERS", int, 50),
        tz_offset_h=get("FMC_TZ_OFFSET_H", float, 9.0),
        pg_pool_max=max(1, get("FMC_PG_POOL_MAX", int, 4)),
        pg_statement_timeout_ms=get("FMC_PG_STATEMENT_TIMEOUT_MS", int, 5000),
        snapshot_ttl_s=max(0.0, get("FMC_SNAPSHOT_TTL_S", float, 5.0)),
        tttm_ttl_s=max(0.0, get("FMC_TTTM_TTL_S", float, 15.0)),
        path_resync_s=get("FMC_PATH_RESYNC_S", float, 600.0),
    )
