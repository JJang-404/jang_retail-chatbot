"""네트워크 없는 가짜 LLM·가짜 도구·가짜 실행기.

출처: 리테일 agent-orchestrator app/tests/fakes.py 의 FakeChatModel·ScriptedLLM 패턴 복사(J-6), 데이터는 FMC 로 교체.
- ScriptedLLM: 시스템 프롬프트로 역할(router/diag/sqlgen/explain/faq)을 알아내 역할별 응답을 돌려준다.
  응답은 문자열·예외·콜러블(messages → 응답) 또는 그 목록(호출 순서대로)이다.
- FakeToolBox: fmc-data·retrieval 응답 모양(계약 yaml)을 따른 메모리 데이터. 호출 기록·실패 주입.
- FakeExecutor: 읽기 전용 실행기 대역. 호출 기록(= DB 호출 수)을 센다.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict

from app.agents.nl2sql.checker import validate_sql
from app.tools.http import tool_error


class FakeChatModel(BaseChatModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    alias: str = "fake"
    temperature: float = 0.0
    handler: Callable[[str, list[BaseMessage]], Any]
    delay_s: float = 0.0

    @property
    def _llm_type(self) -> str:
        return "fake-chat"

    def _result(self, messages: list[BaseMessage]) -> ChatResult:
        out = self.handler(self.alias, messages)
        if isinstance(out, BaseException):
            raise out
        msg = out if isinstance(out, AIMessage) else AIMessage(content=str(out))
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return self._result(messages)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        return self._result(messages)


ROLE_MARKERS = [
    ("router", "의도 분류기"),
    ("diag", "수집 진단 설명 담당자"),
    ("sqlgen", "SQL 생성기"),
    ("explain", "조회 결과 설명 담당자"),
    ("faq", "프로토콜 설명 담당자"),
]


def role_of(messages: list[BaseMessage]) -> str:
    system = " ".join(str(m.content) for m in messages if m.type == "system")
    for role, marker in ROLE_MARKERS:
        if marker in system:
            return role
    return "unknown"


def router_json(scenario: str, score: float = 0.9, second: float = 0.05) -> str:
    scores = {s: second for s in ("F1", "F2", "F3")}
    scores[scenario] = score
    return json.dumps({"scores": scores})


DEFAULTS: dict[str, Any] = {
    "router": router_json("F1"),
    "diag": "- 조치: 네트워크 담당 — LINK-03 스위치 포트·케이블 점검",
    "sqlgen": "```sql\nSELECT count(*) FROM ops.alert WHERE equipment_id = 'EQP-03'\n```",
    "explain": "- 답: EQP-03 알람 3건",
    "faq": "- 뜻: S6F11 은 설비가 이벤트 발생을 호스트에 보고하는 메시지 [PUB-PDF-CE#c3]",
}


class ScriptedLLM:
    """역할별 스크립트 응답 + 호출 기록. LLMProvider 인터페이스(get)를 구현한다."""

    def __init__(self, script: dict[str, Any] | None = None, delay_s: float = 0.0):
        self.script = dict(script or {})
        self.calls: list[dict] = []
        self.delay_s = delay_s
        self._idx: dict[str, int] = {}

    def get(self, alias: str, temperature: float = 0.0, timeout_s: float = 60.0) -> FakeChatModel:
        return FakeChatModel(alias=alias, temperature=temperature, delay_s=self.delay_s,
                             handler=lambda a, msgs, t=temperature: self._answer(a, t, msgs))

    def _answer(self, alias: str, temperature: float, messages: list[BaseMessage]):
        role = role_of(messages)
        self.calls.append({"alias": alias, "role": role, "temperature": temperature, "messages": list(messages)})
        spec = self.script.get(role, DEFAULTS.get(role, "응답"))
        if isinstance(spec, list):
            i = self._idx.get(role, 0)
            self._idx[role] = i + 1
            spec = spec[min(i, len(spec) - 1)]
        return spec(messages) if callable(spec) else spec

    def roles(self) -> list[str]:
        return [c["role"] for c in self.calls]


# ---------------------------------------------------------------------------
# 가짜 도구 (fmc-data.yaml PathStatus·Alert, retrieval.yaml Hit 모양)
# ---------------------------------------------------------------------------
PATHS = {
    "EQP-03": {
        "equipment_id": "EQP-03", "as_of": "2026-01-05T00:14:45Z", "simulated": True,
        "hops": [
            {"hop_id": "EQP-03", "hop_kind": "equipment", "label": "장비 PC", "state": "ok",
             "last_seen": "2026-01-05T00:14:33Z", "gap_s": 12, "expected_s": 5, "owner": "설비 담당"},
            {"hop_id": "LINK-03", "hop_kind": "link", "label": "통신", "state": "down",
             "last_seen": "2026-01-05T00:13:15Z", "gap_s": 90, "expected_s": 5, "owner": "네트워크 담당"},
            {"hop_id": "COL-01", "hop_kind": "collector", "label": "수집기", "state": "ok",
             "last_seen": "2026-01-05T00:14:40Z", "gap_s": 5, "expected_s": 5, "owner": "수집 서버 담당"},
        ],
        "diagnosis": {"hop_id": "LINK-03", "state": "down", "message": "LINK-03 구간 끊김. 마지막 수신 09:13:15.",
                      "owner": "네트워크 담당"},
    },
    "EQP-07": {
        "equipment_id": "EQP-07", "as_of": "2026-01-05T00:07:00Z", "simulated": True,
        "hops": [
            {"hop_id": "EQP-07", "hop_kind": "equipment", "state": "ok", "last_seen": "2026-01-05T00:06:58Z",
             "expected_s": 5},
            {"hop_id": "LINK-07", "hop_kind": "link", "state": "ok", "last_seen": "2026-01-05T00:06:59Z",
             "expected_s": 5},
        ],
        "diagnosis": {"hop_id": None, "state": "ok", "message": "EQP-07 수집 경로 이상 없음."},
    },
}
ALERTS = [
    {"alert_id": 7, "equipment_id": "EQP-03", "hop_id": "LINK-03", "from_state": "ok", "to_state": "down",
     "at_ts": "2026-01-05T00:14:00Z", "message": "EQP-03의 LINK-03(통신) 구간 끊김 의심", "kind": "path"},
]
# fmc-data 0.2.0 값 이상 알람(kind=value, value_anomaly 7항목) — 테스트가 필요할 때 FakeToolBox(value_alerts=…)로 넣는다
VALUE_ALERT = {"alert_id": 31, "equipment_id": "EQP-05", "hop_id": "VALUE", "from_state": "ok", "to_state": "anomaly",
               "at_ts": "2026-01-05T00:20:10Z", "message": "EQP-05 HTR_PV 값 이상", "kind": "value",
               "value_anomaly": {"equipment_id": "EQP-05", "classification": {"label": "히터 열화", "similarity": 0.82},
                                 "sensor": "HTR_PV", "svid": 1004, "value": 352.4, "expected": 349.8,
                                 "rule": "sigma5_single", "recommended_action": "히터 출력·열전대 점검",
                                 "wafer_id": "LOT-05-W03"}}
LINE_SUMMARY = {"as_of": "2026-01-05T00:14:45Z", "run_id": "live", "equipment_total": 8, "normal": 7, "delayed": 0,
                "down": 1, "anomaly": 0, "freshness_max_s": 90.0, "alarms_today": 3,
                "kpi": {"fp_rate": 0.0, "detection_rate": None, "judged_wafers": 120, "alarm_wafers": 0,
                        "source": "judge_loop"}, "simulated": True}
EQUIPMENT = [
    {"equipment_id": f"EQP-{i:02d}", "state": "normal", "last_rx_age_s": 1.0, "worst_state": "ok",
     "diagnosis": {"hop_id": None, "state": "ok", "message": f"EQP-{i:02d}: 모든 구간 정상"}, "value_alarm": False}
    for i in range(1, 9)
]
EQUIPMENT[2] = {"equipment_id": "EQP-03", "state": "down", "last_rx_age_s": 90.0, "worst_state": "down",
                "diagnosis": {"hop_id": "LINK-03", "state": "down", "message": "LINK-03 구간 끊김"}, "value_alarm": False}
TREND = {"equipment_id": "EQP-05", "run_id": "live", "as_of": "2026-01-05T00:20:30Z", "svid": 1004,
         "sensor_name": "HTR_PV", "unit": "degC", "stat": "mean", "mode": "pre",
         "baseline": {"mean": 349.8, "sigma": 0.15, "ucl": 350.3, "lcl": 349.4, "learned_from_wafers": 10},
         "points": [{"wafer_id": "W01", "ts": "2026-01-05T00:19:00Z", "value": 349.9, "flagged": False, "rule": None},
                    {"wafer_id": "W02", "ts": "2026-01-05T00:20:00Z", "value": 352.4, "flagged": True, "rule": "sigma3"}],
         "simulated": True}
CHUNKS = [
    {"chunk_id": "PUB-PDF-CE#c3", "doc_id": "PUB-PDF-CE", "title": "Collection Events 해설", "doc_type": "protocol",
     "message_ids": ["S6F11"], "text": "S6F11 Event Report Send 는 설비가 수집 이벤트 발생을 호스트에 보고하는 메시지이다. "
                                       "호스트는 S6F12 로 응답한다.",
     "snippet": "S6F11 Event Report Send 는 …", "source_url": "https://example.org/ce", "accessed_on": "2026-11-27",
     "license": "공개 문서", "rank": 1, "score_vector": 0.71, "score_rrf": 0.03},
    {"chunk_id": "PUB-PDF-CE#c4", "doc_id": "PUB-PDF-CE", "title": "Collection Events 해설", "doc_type": "protocol",
     "message_ids": ["S6F11", "S1F13"], "text": "이벤트 보고를 받으려면 먼저 S1F13 으로 통신을 수립한다.",
     "snippet": "이벤트 보고를 받으려면 …", "source_url": "https://example.org/ce", "accessed_on": "2026-11-27",
     "license": "공개 문서", "rank": 2, "score_vector": 0.65, "score_rrf": 0.028},
    {"chunk_id": "PUB-HSMS#c1", "doc_id": "PUB-HSMS", "title": "HSMS 개요", "doc_type": "protocol",
     "message_ids": [], "text": "HSMS 는 TCP/IP 위에서 SECS-II 메시지를 주고받는 규격이다.", "snippet": "HSMS 는 …",
     "source_url": "https://example.org/hsms", "accessed_on": "2026-11-27", "license": "공개 문서", "rank": 3,
     "score_vector": 0.55, "score_rrf": 0.025},
]


class FakeToolBox:
    def __init__(self, fail: dict[str, str] | None = None, top_score: float | None = None,
                 chunks: list[dict] | None = None, threshold_passed: bool | None = None,
                 msg_in_top5: bool | None = None, omit_msg_in_top5: bool = False,
                 value_alerts: list[dict] | None = None, equipment: list[dict] | None = None):
        self.fail = fail or {}
        self.top_score = top_score
        self.chunks = CHUNKS if chunks is None else chunks
        self.threshold_passed = threshold_passed
        self.msg_in_top5 = msg_in_top5
        self.omit_msg_in_top5 = omit_msg_in_top5
        self.value_alerts = value_alerts or []
        self.equipment = EQUIPMENT if equipment is None else equipment
        self.calls: list[tuple[str, dict]] = []

    def _failed(self, name: str):
        code = self.fail.get(name)
        if code:
            return tool_error(code, f"{name}: 주입된 실패", code in ("TIMEOUT", "UPSTREAM_ERROR"))
        return None

    async def get_path_status(self, equipment_id):
        self.calls.append(("get_path_status", {"equipment_id": equipment_id}))
        if err := self._failed("get_path_status"):
            return err
        if equipment_id not in PATHS:
            return tool_error("NOT_FOUND", "get_path_status: 대상 없음(404)", False)
        return json.loads(json.dumps(PATHS[equipment_id]))

    async def list_alerts(self, equipment_id=None, since=None, until=None, limit=20):
        self.calls.append(("list_alerts", {"equipment_id": equipment_id}))
        if err := self._failed("list_alerts"):
            return err
        items = self.value_alerts + ALERTS
        return {"items": [a for a in items if not equipment_id or a["equipment_id"] == equipment_id][:limit],
                "simulated": True}

    async def get_line_summary(self):
        self.calls.append(("get_line_summary", {}))
        if err := self._failed("get_line_summary"):
            return err
        return json.loads(json.dumps(LINE_SUMMARY))

    async def list_equipment(self):
        self.calls.append(("list_equipment", {}))
        if err := self._failed("list_equipment"):
            return err
        return {"as_of": LINE_SUMMARY["as_of"], "run_id": "live", "items": json.loads(json.dumps(self.equipment)),
                "simulated": True}

    async def get_trend(self, equipment_id, svid, wafers=20):
        self.calls.append(("get_trend", {"equipment_id": equipment_id, "svid": svid, "wafers": wafers}))
        if err := self._failed("get_trend"):
            return err
        return dict(json.loads(json.dumps(TREND)), equipment_id=equipment_id, svid=svid)

    async def search_hybrid(self, query, k=5, doc_types=None):
        self.calls.append(("search_hybrid", {"query": query, "k": k, "doc_types": doc_types}))
        if err := self._failed("search_hybrid"):
            return err
        hits = [dict(c) for c in self.chunks][:k]
        top = self.top_score if self.top_score is not None else max((h["score_vector"] for h in hits), default=0.0)
        passed = self.threshold_passed if self.threshold_passed is not None else top >= 0.6
        # retrieval-service(W1-P4-03) 응답 모양: 질의 번호가 모두 상위 5개에 있으면 msg_in_top5=true, 번호 없으면 null
        import re
        asked = list(dict.fromkeys(f"S{int(x)}F{int(y)}" for x, y in
                                   re.findall(r"(?<![A-Za-z0-9])S(\d+)F(\d+)(?![0-9])", query.upper())))
        have = {m for h in hits[:5] for m in h.get("message_ids", [])}
        missing = [m for m in asked if m not in have]
        in_top5 = None if not asked else not missing
        if self.msg_in_top5 is not None:
            in_top5 = self.msg_in_top5
        result = {"hits": hits, "top_score": top, "threshold": 0.6, "threshold_passed": passed,
                  "query_message_ids": asked, "msg_in_top5": in_top5, "gate": {"missing_message_ids": missing}}
        if self.omit_msg_in_top5:  # 구버전 응답(필드 없음) 흉내
            result.pop("msg_in_top5")
        return result

    def names(self) -> list[str]:
        return [n for n, _ in self.calls]


class FakeExecutor:
    """읽기 전용 실행기 대역 — 실제 실행기처럼 실행 직전 검사기를 다시 부르고, 통과한 것만 '실행'으로 센다."""

    def __init__(self, result: dict | Callable[[str], dict] | None = None):
        self.result = result if result is not None else {"columns": ["count"], "rows": [[3]], "row_count": 1,
                                                         "truncated": False}
        self.calls: list[str] = []

    async def execute(self, sql: str) -> dict:
        if not validate_sql(sql)["ok"]:
            return tool_error("SQL_REJECTED", "execute_readonly: 검사 실패", False)
        self.calls.append(sql)
        return self.result(sql) if callable(self.result) else self.result
