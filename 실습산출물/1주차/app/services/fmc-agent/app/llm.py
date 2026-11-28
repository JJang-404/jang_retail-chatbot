"""LLM — langchain-openai ChatOpenAI 를 AI Gateway(LiteLLM, OpenAI 호환)로 부른다.

출처: 리테일 agent-orchestrator app/llm.py 복사(J-6). 바뀐 점: base_url 은 LLM_BASE_URL 이 있으면 그것(Ollama /v1 직접 — 로컬 평가용).

공식 문서 확인(R-4, 2026-11-14)
- `from langchain_openai import ChatOpenAI`, `base_url`·`api_key`·`model`·`temperature`·`timeout`·`max_retries`
  — https://docs.langchain.com/oss/python/integrations/chat/openai
  (설치본 1.8.0 필드: model_name(alias model)·openai_api_base(alias base_url)·openai_api_key(alias api_key)·
   request_timeout(alias timeout) — `ChatOpenAI.model_fields`로 확인)
- `create_agent(model: str | BaseChatModel, ...)` — 모델 인스턴스를 그대로 넘길 수 있다
  — https://reference.langchain.com/python/langchain/agents/factory/create_agent
- 참고: 공식 문서는 LiteLLM 처럼 OpenAI 형식을 확장하는 공급자에는 전용 패키지를 권한다.
  여기서는 표준 chat completions 필드만 쓰므로 ChatOpenAI 로 충분하다(과제 지정). 실연동으로 확인.

노드별 별칭: router = chat-small, 워커(diag·nl2sql·faq) = chat-large (W1-P3-01 §3.1). temperature 0.
FMC 워커는 LLM 에 도구를 묶지 않는다 — 근거는 코드가 먼저 가져오고 LLM 은 문장만 쓴다(W1-P3-04 §1, ADR-203).
"""

from __future__ import annotations

from typing import Protocol

from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

from app.config import Settings


class LLMProvider(Protocol):
    def get(self, alias: str, temperature: float = 0.0, timeout_s: float = 60.0) -> BaseChatModel: ...


class GatewayLLMProvider:
    """별칭·온도별 ChatOpenAI 인스턴스를 캐시해서 돌려준다."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: dict[tuple, BaseChatModel] = {}

    def get(self, alias: str, temperature: float = 0.0, timeout_s: float = 60.0) -> BaseChatModel:
        from langchain_openai import ChatOpenAI

        key = (alias, temperature, timeout_s)
        if key not in self._cache:
            self._cache[key] = ChatOpenAI(
                model=alias,
                base_url=self.settings.llm_base_url,
                api_key=SecretStr(self.settings.litellm_master_key or "missing-key"),
                temperature=temperature,
                timeout=timeout_s,
                max_retries=0,  # 재시도는 LiteLLM(num_retries=1)·critic 루프가 맡는다
            )
        return self._cache[key]
