"""HTTP 도구 — get_path_status·list_alerts·get_line_summary·list_equipment·get_trend(fmc-data), search_hybrid(retrieval-service).

W1-P3-06-H(2026-11-27): fmc-data 0.2.0 실시간 데이터 경로 3개 추가 — `/line/summary`(라인 현황), `/equipment`(8대, items 감쌈),
`/equipment/{id}/trend`(웨이퍼 요약값 추세). `/alerts` 항목의 kind(path·value)·value_anomaly(7항목)는 그대로 넘긴다.

출처: 리테일 agent-orchestrator app/tools/toolbox.py 복사 후 교체(J-6). 리테일 4종(catalog·graph) → FMC 3종.
입력 계약은 W1-P3-04 §5, 경로·응답은 P3_설계/api/fmc-data.yaml·retrieval.yaml.
계약 위반 입력은 HTTP 를 부르지 않고 BAD_INPUT 을 돌려준다. 예외를 던지지 않는다(오류 형식은 http.tool_error).
NL2SQL 도구(validate_sql·execute_readonly)는 HTTP 가 아니라 app/agents/nl2sql/ 에 있다.
"""

from __future__ import annotations

import re
from typing import Protocol
from urllib.parse import quote

import httpx

from app.tools.http import call_json, is_error, tool_error

DOC_TYPES = {"protocol", "guide"}
ID_TOKEN = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")  # fmc-data.yaml IdToken
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")


class ToolBox(Protocol):
    """그래프 노드가 쓰는 HTTP 도구 인터페이스. 테스트는 같은 메서드를 가진 가짜 객체를 넣는다."""

    async def get_path_status(self, equipment_id: str) -> dict: ...

    async def list_alerts(self, equipment_id: str | None = None, since: str | None = None,
                          until: str | None = None, limit: int = 20) -> dict: ...

    async def search_hybrid(self, query: str, k: int = 5, doc_types: list[str] | None = None) -> dict: ...

    async def get_line_summary(self) -> dict: ...

    async def list_equipment(self) -> dict: ...

    async def get_trend(self, equipment_id: str, svid: int, wafers: int = 20) -> dict: ...


class HttpToolBox:
    def __init__(self, client: httpx.AsyncClient, fmc_data_url: str, retrieval_url: str,
                 fmc_data_timeout_s: float = 5.0, retrieval_timeout_s: float = 10.0):
        self.client = client
        self.fmc_data_url = fmc_data_url.rstrip("/")
        self.retrieval_url = retrieval_url.rstrip("/")
        self.fmc_data_timeout_s = fmc_data_timeout_s
        self.retrieval_timeout_s = retrieval_timeout_s

    # --- fmc-data ------------------------------------------------------------
    async def get_path_status(self, equipment_id: str) -> dict:
        if not isinstance(equipment_id, str) or not ID_TOKEN.match(equipment_id):
            return tool_error("BAD_INPUT", "get_path_status: equipment_id 형식 오류", False)
        result = await call_json(self.client, "get_path_status", "GET",
                                 f"{self.fmc_data_url}/api/fmc/equipment/{quote(equipment_id)}/path",
                                 timeout_s=self.fmc_data_timeout_s)
        if not is_error(result) and (not isinstance(result.get("hops"), list)
                                     or not isinstance(result.get("diagnosis"), dict)):
            return tool_error("UPSTREAM_ERROR", "get_path_status: 응답에 hops·diagnosis 없음", False)
        return result

    async def list_alerts(self, equipment_id: str | None = None, since: str | None = None,
                          until: str | None = None, limit: int = 20) -> dict:
        if equipment_id and not ID_TOKEN.match(equipment_id):
            return tool_error("BAD_INPUT", "list_alerts: equipment_id 형식 오류", False)
        for name, value in (("since", since), ("until", until)):
            if value and not _TS.match(value):
                return tool_error("BAD_INPUT", f"list_alerts: {name} 는 date-time", False)
        if not (1 <= int(limit) <= 1000):
            return tool_error("BAD_INPUT", "list_alerts: limit 은 1~1000", False)
        params = {"equipment_id": equipment_id, "since": since, "until": until, "limit": int(limit)}
        result = await call_json(self.client, "list_alerts", "GET", f"{self.fmc_data_url}/api/fmc/alerts",
                                 params={k: v for k, v in params.items() if v not in (None, "")},
                                 timeout_s=self.fmc_data_timeout_s)
        if not is_error(result) and not isinstance(result.get("items"), list):
            return tool_error("UPSTREAM_ERROR", "list_alerts: 응답에 items 없음", False)
        return result

    async def get_line_summary(self) -> dict:
        result = await call_json(self.client, "get_line_summary", "GET", f"{self.fmc_data_url}/api/fmc/line/summary",
                                 timeout_s=self.fmc_data_timeout_s)
        if not is_error(result) and not isinstance(result.get("equipment_total"), int):
            return tool_error("UPSTREAM_ERROR", "get_line_summary: 응답에 equipment_total 없음", False)
        return result

    async def list_equipment(self) -> dict:
        result = await call_json(self.client, "list_equipment", "GET", f"{self.fmc_data_url}/api/fmc/equipment",
                                 timeout_s=self.fmc_data_timeout_s)
        if not is_error(result) and not isinstance(result.get("items"), list):
            return tool_error("UPSTREAM_ERROR", "list_equipment: 응답에 items 없음", False)
        return result

    async def get_trend(self, equipment_id: str, svid: int, wafers: int = 20) -> dict:
        if not isinstance(equipment_id, str) or not ID_TOKEN.match(equipment_id):
            return tool_error("BAD_INPUT", "get_trend: equipment_id 형식 오류", False)
        if not isinstance(svid, int) or svid < 0 or not (1 <= int(wafers) <= 500):
            return tool_error("BAD_INPUT", "get_trend: svid ≥ 0, wafers 1~500", False)
        result = await call_json(self.client, "get_trend", "GET",
                                 f"{self.fmc_data_url}/api/fmc/equipment/{quote(equipment_id)}/trend",
                                 params={"svid": svid, "wafers": int(wafers)}, timeout_s=self.fmc_data_timeout_s)
        if not is_error(result) and not isinstance(result.get("points"), list):
            return tool_error("UPSTREAM_ERROR", "get_trend: 응답에 points 없음", False)
        return result

    # --- retrieval-service -----------------------------------------------------
    async def search_hybrid(self, query: str, k: int = 5, doc_types: list[str] | None = None) -> dict:
        if not isinstance(query, str) or not (1 <= len(query.strip()) <= 1000):
            return tool_error("BAD_INPUT", "search_hybrid: query 는 1~1000자", False)
        if not (1 <= int(k) <= 20):
            return tool_error("BAD_INPUT", "search_hybrid: k 는 1~20", False)
        if doc_types and not set(doc_types) <= DOC_TYPES:
            return tool_error("BAD_INPUT", f"search_hybrid: doc_types 는 {sorted(DOC_TYPES)} 중", False)
        body: dict = {"query": query.strip(), "k": int(k)}
        if doc_types:
            body["doc_types"] = list(doc_types)
        result = await call_json(self.client, "search_hybrid", "POST", f"{self.retrieval_url}/v1/search/hybrid",
                                 json_body=body, timeout_s=self.retrieval_timeout_s)
        if not is_error(result) and not isinstance(result.get("hits"), list):
            return tool_error("UPSTREAM_ERROR", "search_hybrid: 응답에 hits 없음", False)
        return result
