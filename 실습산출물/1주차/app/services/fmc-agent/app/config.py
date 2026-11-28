"""환경 변수 설정 (B-7: 설정은 환경 변수로만, 비밀은 K8s Secret → env).

출처: 리테일 agent-orchestrator app/config.py 복사 후 FMC로 교체(J-6).

| 변수 | 기본값 | 설명 |
|---|---|---|
| AI_GATEWAY_URL | http://ai-gateway.ai.svc.cluster.local:4000 | LiteLLM 프록시. ChatOpenAI base_url 은 여기에 `/v1`을 붙인다 |
| LLM_BASE_URL | (없음) | 있으면 AI_GATEWAY_URL 대신 그대로 쓴다(예: Ollama OpenAI 호환 `http://localhost:11434/v1` — 로컬 평가용) |
| LITELLM_MASTER_KEY | (없음) | LiteLLM 키 — Secret → env 로만(R-3). 로그에 쓰지 않는다 |
| FMC_DATA_URL | http://fmc-data.fmc-app.svc.cluster.local:8082 | get_path_status·list_alerts |
| RETRIEVAL_URL | http://retrieval-service.fmc-app.svc.cluster.local:8001 | search_hybrid |
| MODEL_ROUTER / MODEL_WORKER | chat-small / chat-large | LiteLLM 별칭(W1-P3-01 §3.1). Ollama 직접이면 실제 모델 이름 |
| ROUTER_TIMEOUT_S / WORKER_TIMEOUT_S | 60 / 120 | LLM 호출 1회 상한(W1-P3-01 §3.1) |
| FMC_DATA_TIMEOUT_S / RETRIEVAL_TIMEOUT_S | 5 / 10 | 도구 호출 상한(W1-P3-01 §3.3) |
| REQUEST_TIMEOUT_S | 150 | 한 턴 마감(W1-P3-01 §3.3) → error(UPSTREAM_TIMEOUT) |
| RECURSION_LIMIT | 25 | 그래프 실행 상한(설계 §4 이중 안전장치) |
| FAQ_MIN_SCORE | 0.6 | 근거 게이트 임계(FMC-F005-AC2) |
| NL2SQL_PG_HOST / NL2SQL_PG_PORT / NL2SQL_PG_DB | postgresql.fmc-store.svc.cluster.local / 5432 / fmc | 읽기 전용 실행 대상(FMC 저장소 `fmc-store`, W1-P4-01). 2026-11-27 W1-P3-06-H: 리테일 주소였던 기본값 수정(E2E F-7) |
| NL2SQL_PG_USER | fmc_ro | 코드가 fmc_ro 외 값을 거부한다(ADR-204) |
| FMC_RO_PASSWORD | (없음) | fmc_ro 비밀번호 — Secret → env 로만(R-3) |
| SCHEMA_CATALOG_PATH | app/agents/nl2sql/schema_catalog.json | NL2SQL 프롬프트 카탈로그 |
| DISPLAY_TZ | Asia/Seoul | 답에 쓰는 시각의 시간대(F1 마지막 수신 시각) |
| FMC_SIMULATED | 1 | 1 = 시뮬레이터 데이터로 도는 배포 → 모든 응답 done.simulated=true(FMC-F007-AC3, E2E F-3). 실데이터 연결 시 0 |
| ROUTER_FAST_PATH | 1 | 1 = 단서어가 F1 하나뿐이고 설비 ID 가 있으면 router LLM 없이 F1(첫 token 3초, FMC-F003-AC3) |
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CATALOG = str(Path(__file__).resolve().parent / "agents" / "nl2sql" / "schema_catalog.json")
READONLY_ROLE = "fmc_ro"  # ADR-204 — 이 값은 환경 변수로 바꿀 수 없다


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


@dataclass(frozen=True)
class Settings:
    ai_gateway_url: str = "http://ai-gateway.ai.svc.cluster.local:4000"
    llm_base_url_override: str = ""
    litellm_master_key: str = field(default="", repr=False)  # repr 에서 숨김(R-3)
    fmc_data_url: str = "http://fmc-data.fmc-app.svc.cluster.local:8082"
    retrieval_url: str = "http://retrieval-service.fmc-app.svc.cluster.local:8001"
    model_router: str = "chat-small"
    model_worker: str = "chat-large"
    router_timeout_s: float = 60.0
    worker_timeout_s: float = 120.0
    fmc_data_timeout_s: float = 5.0
    retrieval_timeout_s: float = 10.0
    request_timeout_s: float = 150.0
    recursion_limit: int = 25
    faq_min_score: float = 0.6
    pg_host: str = "postgresql.fmc-store.svc.cluster.local"
    pg_port: int = 5432
    pg_db: str = "fmc"
    pg_user: str = READONLY_ROLE
    pg_password: str = field(default="", repr=False)
    schema_catalog_path: str = DEFAULT_CATALOG
    display_tz: str = "Asia/Seoul"
    simulated_data: bool = True
    router_fast_path: bool = True

    @property
    def llm_base_url(self) -> str:
        return self.llm_base_url_override or self.ai_gateway_url.rstrip("/") + "/v1"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            ai_gateway_url=_env("AI_GATEWAY_URL", cls.ai_gateway_url),
            llm_base_url_override=_env("LLM_BASE_URL", ""),
            litellm_master_key=os.environ.get("LITELLM_MASTER_KEY", ""),
            fmc_data_url=_env("FMC_DATA_URL", cls.fmc_data_url),
            retrieval_url=_env("RETRIEVAL_URL", cls.retrieval_url),
            model_router=_env("MODEL_ROUTER", cls.model_router),
            model_worker=_env("MODEL_WORKER", cls.model_worker),
            router_timeout_s=float(_env("ROUTER_TIMEOUT_S", str(cls.router_timeout_s))),
            worker_timeout_s=float(_env("WORKER_TIMEOUT_S", str(cls.worker_timeout_s))),
            fmc_data_timeout_s=float(_env("FMC_DATA_TIMEOUT_S", str(cls.fmc_data_timeout_s))),
            retrieval_timeout_s=float(_env("RETRIEVAL_TIMEOUT_S", str(cls.retrieval_timeout_s))),
            request_timeout_s=float(_env("REQUEST_TIMEOUT_S", str(cls.request_timeout_s))),
            recursion_limit=int(_env("RECURSION_LIMIT", str(cls.recursion_limit))),
            faq_min_score=float(_env("FAQ_MIN_SCORE", str(cls.faq_min_score))),
            pg_host=_env("NL2SQL_PG_HOST", cls.pg_host),
            pg_port=int(_env("NL2SQL_PG_PORT", str(cls.pg_port))),
            pg_db=_env("NL2SQL_PG_DB", cls.pg_db),
            pg_user=_env("NL2SQL_PG_USER", cls.pg_user),
            pg_password=os.environ.get("FMC_RO_PASSWORD", ""),
            schema_catalog_path=_env("SCHEMA_CATALOG_PATH", cls.schema_catalog_path),
            display_tz=_env("DISPLAY_TZ", cls.display_tz),
            simulated_data=_env("FMC_SIMULATED", "1") not in ("0", "false", "False"),
            router_fast_path=_env("ROUTER_FAST_PATH", "1") not in ("0", "false", "False"),
        )
