"""구조화 JSON 로그 — 한 줄에 JSON 하나(stdout), 모든 줄에 request_id.

출처(J-6 복사): 리테일 실습산출물/1주차/app/services/retrieval-service/retrieval_service/main.py 의
``request_id_var``·``JsonFormatter``·``setup_logging``. 수정: service 이름 fmc-data, 시끄러운 로거 목록(psycopg).
"""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class JsonFormatter(logging.Formatter):
    _std = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
            "service": "fmc-data",
        }
        for k, v in record.__dict__.items():
            if k not in self._std and not k.startswith("_"):
                payload[k] = v
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for noisy in ("psycopg", "httpx", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
