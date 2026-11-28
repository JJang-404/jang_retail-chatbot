"""하위 서비스 HTTP 호출 공통부 (출처: 리테일 agent-orchestrator app/tools/http.py 복사, ToolFailure 추가 — J-6) — X-Request-Id 전달과 설계서 §5 '오류 형식' 변환.

툴은 예외를 던지지 않고 항상 dict 를 돌려준다. 실패하면
    {"error": {"code": TIMEOUT|UPSTREAM_ERROR|NOT_FOUND|BAD_INPUT, "message": str, "retryable": bool}}
를 돌려 워커·critic 이 판단하게 한다.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.logging_setup import request_id_var

log = logging.getLogger("tools")


def tool_error(code: str, message: str, retryable: bool) -> dict:
    return {"error": {"code": code, "message": message, "retryable": retryable}}


def is_error(result: Any) -> bool:
    return isinstance(result, dict) and isinstance(result.get("error"), dict)


async def call_json(
    client: httpx.AsyncClient,
    tool: str,
    method: str,
    url: str,
    *,
    params: dict | None = None,
    json_body: dict | None = None,
    timeout_s: float = 5.0,
) -> dict:
    """HTTP 를 부르고 JSON(dict) 또는 오류 형식을 돌려준다."""
    headers = {"X-Request-Id": request_id_var.get(), "Accept": "application/json"}
    started = time.perf_counter()
    status: int | None = None
    try:
        resp = await client.request(method, url, params=params, json=json_body, headers=headers, timeout=timeout_s)
        status = resp.status_code
        if resp.status_code == 404:
            return tool_error("NOT_FOUND", f"{tool}: 대상 없음(404)", False)
        if resp.status_code in (400, 422):
            return tool_error("BAD_INPUT", f"{tool}: 요청 형식 오류({resp.status_code})", False)
        if resp.status_code >= 500:
            return tool_error("UPSTREAM_ERROR", f"{tool}: 하위 서비스 오류({resp.status_code})", True)
        if resp.status_code >= 300:
            return tool_error("UPSTREAM_ERROR", f"{tool}: 예상하지 못한 응답({resp.status_code})", False)
        data = resp.json()
        if not isinstance(data, dict):
            return tool_error("UPSTREAM_ERROR", f"{tool}: 응답이 JSON 객체가 아님", False)
        return data
    except httpx.TimeoutException:
        return tool_error("TIMEOUT", f"{tool}: {timeout_s:g}초 안에 응답 없음", True)
    except (httpx.HTTPError, ValueError) as exc:  # 연결 실패·JSON 파싱 실패
        return tool_error("UPSTREAM_ERROR", f"{tool}: {type(exc).__name__}", True)
    finally:
        log.info(
            "tool_call",
            extra={"tool": tool, "status": status, "duration_ms": int((time.perf_counter() - started) * 1000)},
        )


class ToolFailure(Exception):
    """노드가 도구 오류를 더 진행할 수 없다고 판단할 때 던진다 → API 가 error 이벤트로 바꾼다(W1-P3-01 §3.3).

    TIMEOUT → UPSTREAM_TIMEOUT, 그 밖 → UPSTREAM_ERROR.
    """

    def __init__(self, tool: str, error: dict):
        self.tool = tool
        self.code = error.get("code", "UPSTREAM_ERROR")
        self.retryable = bool(error.get("retryable"))
        super().__init__(f"{tool}: {error.get('message', self.code)}")

    @property
    def event_code(self) -> str:
        return "UPSTREAM_TIMEOUT" if self.code == "TIMEOUT" else "UPSTREAM_ERROR"
