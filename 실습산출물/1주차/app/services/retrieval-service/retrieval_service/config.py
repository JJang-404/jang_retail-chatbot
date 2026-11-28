"""환경 변수 설정.

출처(J-6): 리테일 ``실습산출물/1주차/app/services/retrieval-service/retrieval_service/config.py`` 를 복사한 뒤 수정 —
그래프 DB 설정·어휘 게이트 삭제, 기본 주소를 FMC 네임스페이스(fmc-store·ai)·별칭 fmc-kb 로, 메시지 번호 가중·
시드 파일 이름·임베딩 상태 확인 경로 추가.

모든 설정은 환경 변수로만 받는다(코드·이미지에 값을 굽지 않는다). 비밀(``LITELLM_MASTER_KEY``)은 K8s Secret 에서
주입되며 이 모듈은 값을 로그나 응답에 싣지 않는다(R-3). ``Settings.public_dict()`` 는 비밀을 뺀 설정만 돌려준다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_seed_dir() -> str:
    """기본 시드 위치. 저장소에서는 app/services/retrieval-service → app/data/seed,
    컨테이너(/app/retrieval_service)처럼 상위 폴더가 모자라면 /app/seed(Dockerfile 의 SEED_DIR 과 같음)."""
    parents = Path(__file__).resolve().parents
    if len(parents) > 3:
        candidate = parents[3] / "data" / "seed"
        if candidate.is_dir():
            return str(candidate)
    return "/app/seed"


_DEFAULT_SEED_DIR = _default_seed_dir()


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    """서비스 설정. 기본값은 k3d 클러스터 내부 DNS(W1-P3-01 아키텍처설계서 §1.2: 색인 fmc-store, ai-gateway ai)."""

    es_url: str = field(default_factory=lambda: os.getenv("ES_URL", "http://elasticsearch.fmc-store.svc.cluster.local:9200"))
    es_alias: str = field(default_factory=lambda: os.getenv("ES_ALIAS", "fmc-kb"))
    qdrant_url: str = field(default_factory=lambda: os.getenv("QDRANT_URL", "http://qdrant.fmc-store.svc.cluster.local:6333"))
    qdrant_alias: str = field(default_factory=lambda: os.getenv("QDRANT_ALIAS", "fmc-kb"))
    # OpenAI 호환 임베딩 서버의 기준 주소(경로 /v1/embeddings 를 붙인다). LiteLLM 또는 호스트 Ollama(http://localhost:11434)
    ai_gateway_url: str = field(default_factory=lambda: os.getenv("AI_GATEWAY_URL", "http://ai-gateway.ai.svc.cluster.local:4000"))
    ai_gateway_health_path: str = field(default_factory=lambda: os.getenv("AI_GATEWAY_HEALTH_PATH", "/health/readiness"))
    litellm_master_key: str = field(default_factory=lambda: os.getenv("LITELLM_MASTER_KEY", ""), repr=False)
    embed_model: str = field(default_factory=lambda: os.getenv("EMBED_MODEL", "embed"))
    embed_dim: int = field(default_factory=lambda: _env_int("EMBED_DIM", 1024))
    embed_batch_size: int = field(default_factory=lambda: _env_int("EMBED_BATCH_SIZE", 16))
    seed_dir: str = field(default_factory=lambda: os.getenv("SEED_DIR", _DEFAULT_SEED_DIR))
    seed_file: str = field(default_factory=lambda: os.getenv("SEED_FILE", "protocol_corpus.json"))
    # 근거 게이트 임계치(정본 FMC-F005-AC2 0.6). 최종 판정은 fmc-agent 가 하고, 여기서는 판정 재료를 함께 준다.
    threshold: float = field(default_factory=lambda: _env_float("RETRIEVAL_THRESHOLD", 0.60))
    rrf_k: int = field(default_factory=lambda: _env_int("RRF_K", 60))
    candidate_n: int = field(default_factory=lambda: _env_int("RETRIEVAL_CANDIDATES", 20))
    # 질의에 메시지 번호가 있을 때 BM25 질의의 msg_id term 가중(ES boost)
    msg_boost: float = field(default_factory=lambda: _env_float("MSG_ID_BOOST", 5.0))
    # 메시지 단위 청킹: 본문이 이 길이를 넘으면 메시지 번호가 바뀌는 문장에서 나눈다
    chunk_max_chars: int = field(default_factory=lambda: _env_int("CHUNK_MAX_CHARS", 600))
    http_timeout_s: float = field(default_factory=lambda: _env_float("HTTP_TIMEOUT_S", 30.0))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    def public_dict(self) -> dict:
        """비밀을 뺀 설정(로그·디버그용)."""
        return {
            "es_url": self.es_url,
            "es_alias": self.es_alias,
            "qdrant_url": self.qdrant_url,
            "qdrant_alias": self.qdrant_alias,
            "ai_gateway_url": self.ai_gateway_url,
            "ai_gateway_health_path": self.ai_gateway_health_path,
            "litellm_master_key_set": bool(self.litellm_master_key),
            "embed_model": self.embed_model,
            "embed_dim": self.embed_dim,
            "seed_dir": self.seed_dir,
            "seed_file": self.seed_file,
            "threshold": self.threshold,
            "rrf_k": self.rrf_k,
            "candidate_n": self.candidate_n,
            "msg_boost": self.msg_boost,
            "chunk_max_chars": self.chunk_max_chars,
        }


def load_settings() -> Settings:
    return Settings()
