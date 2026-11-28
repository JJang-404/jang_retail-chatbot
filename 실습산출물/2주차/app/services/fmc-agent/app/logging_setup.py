"""구조화 JSON 로그 — 모든 줄에 requestId 를 넣는다(NFR-06).

요청 ID 는 contextvar 에 두고, 툴 HTTP 호출(X-Request-Id 헤더)과 로그가 같은 값을 읽는다.
LangGraph 노드는 asyncio 태스크로 실행되는데, 태스크는 생성 시점의 context 를 복사하므로
API 핸들러에서 set 한 값이 노드·툴까지 전달된다.
비밀 값(LITELLM_MASTER_KEY 등)은 절대 extra 로 넘기지 않는다(R-3).
"""

from __future__ import annotations

import contextvars
import json
import logging
import sys
import time

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created))
            + f".{int(record.msecs):03d}",
            "level": record.levelname,
            "logger": record.name,
            "requestId": request_id_var.get(),
            "msg": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
    root.setLevel(level)
    # httpx 는 요청 URL 을 INFO 로 찍는다(키는 헤더라 노출되지 않지만 소음이 커서 WARNING 으로).
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
