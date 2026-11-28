"""diag_agent (F1, FC-05) — 도구 결과 → **코드 진단 줄 먼저 스트리밍** → LLM 조치 줄 → critic. 판정은 fmc-data 코드가 한다(ADR-203).

리테일 product_agent 자리. W1-P3-06-H(2026-11-27) 개정 — 첫 token(FMC-F003-AC3)·사실 일치·현장 문체·실시간 데이터.

순서
1. 도구 호출(코드). 질문에 따라 세 갈래(mode)
   - path : 설비 ID 있음 → get_path_status(1회 이상, FMC-F003-AC1) + list_alerts(설비) — S1 기본
   - value: 값 이상 단서(값 이상·센서 값·추세·FDC …) → list_alerts(kind=value 7항목) + get_line_summary
            (+ 이상 항목이 있으면 get_trend 로 그 센서 최근 20매)
   - line : 설비 ID 없음 → get_line_summary + list_equipment(8대). 문제 설비가 1대면 그 설비로 path 진행
   404 → '설비 없음' 답, 그 밖 오류 → error 이벤트(get_path_status), 보조 도구 실패는 진행.
2. 코드가 도구 필드를 그대로 써서 진단 줄(개조식: 상태·마지막 수신·근거·최근 알람)을 만들고 **LLM 호출 전에**
   citation → token 으로 보낸다(state.streamed). 이 줄은 도구 결과 그대로라 critic 대상이 아니다.
3. LLM(chat-large)은 그 뒤에 붙일 '조치' 줄 1~2개만 쓴다. 실패 → 코드 조치 줄(code_action).
4. critic(check_f1)이 조치 줄의 구간·시각·숫자·부정 표현·문체를 도구 결과와 대조한다. 어긋나면 코드 조치 줄로 대체.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from typing import Literal
from zoneinfo import ZoneInfo

from langgraph.types import Command

from app.agents.common import Deps, call_llm, critique_block, emit_early, last_user_text, node_start, trace_entry
from app.agents.style import STYLE_RULE, as_bullets
from app.tools.http import ToolFailure, is_error
from app.tools.untrusted import wrap_untrusted

STATE_KO = {"ok": "정상", "delayed": "지연", "down": "끊김", "unknown": "판정 불가", "pending": "신호 대기",
            "anomaly": "값 이상", "normal": "정상", "requal": "재인증 중"}
KIND_KO = {"equipment": "장비 PC", "link": "통신", "collector": "수집기", "sensor_controller": "센서 컨트롤러"}
# 판정 규칙 배수(fmc-data.yaml info.description — 트레이서 judge: 기대 주기 2배 지연·5배 끊김). 근거 줄 표기용
DELAY_X, DOWN_X = 2, 5

VALUE_CUE = re.compile(r"값\s*(이상|이탈|튀)|이상\s*(값|감지|알람|징후|있)|센서\s*값|추세|트렌드|드리프트|σ|시그마|"
                       r"anomaly|FDC|이상치|값이\s*(이상|튀)", re.IGNORECASE)

SYSTEM_PROMPT = """너는 FMC 수집 진단 설명 담당자다.
[진단 — 이미 보낸 줄]은 코드가 도구 결과로 만든 사실이고 작업자에게 이미 나갔다. 할 일은 그 뒤에 붙일 조치 줄만 쓰는 것이다.
규칙:
1. 1~2줄. 첫 줄은 '- 조치: …', 필요하면 '- 확인: …'. 합계 120자 이내.
2. 구간 ID·시각·숫자는 [진단]과 <tool_data> 에 있는 것만 글자 그대로 쓴다. 새 숫자·시각·구간을 만들지 않는다.
   마지막 수신 시각이 있으면 '기록 없음'·'알 수 없음'이라고 쓰지 않는다.
3. 상태를 바꾸지 않는다. 원인 구간이 있으면 그 구간과 담당 기준으로 조치를 쓴다. 원인 구간이 없으면 '조치: 없음'으로 시작한다.
4. [진단] 줄을 다시 쓰지 않는다.
""" + STYLE_RULE


# --------------------------------------------------------------------------- 공통 표기
def fmt_time(ts: str | None, tz: str) -> str | None:
    if not ts:
        return None
    try:
        value = dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(ZoneInfo(tz)).strftime("%H:%M:%S")


def _num(v) -> str:
    """숫자 표기 — 정수는 그대로, 소수는 1자리(critic 은 도구 값의 반올림 표기를 허용한다)."""
    if v is None:
        return "-"
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:.1f}"


def key_facts(path: dict, tz: str) -> dict:
    """원인 구간·상태·마지막 수신 시각·담당(FMC-F003-AC1 3항목) + 구간별 사실."""
    diag = path.get("diagnosis") or {}
    hops = path.get("hops") or []
    cause = diag.get("hop_id")
    hop = next((h for h in hops if h.get("hop_id") == cause), {}) if cause else {}
    return {"equipment_id": path.get("equipment_id"), "cause_hop": cause, "state": diag.get("state") or "unknown",
            "hop_kind": hop.get("hop_kind"), "last_seen": fmt_time(hop.get("last_seen"), tz) if cause else None,
            "gap_s": hop.get("gap_s"), "expected_s": hop.get("expected_s"),
            "owner": diag.get("owner") or hop.get("owner"), "message": diag.get("message", ""),
            "as_of": fmt_time(path.get("as_of"), tz),
            "hops": [{"hop_id": h.get("hop_id"), "kind": KIND_KO.get(h.get("hop_kind"), h.get("hop_kind")),
                      "state": h.get("state"), "last_seen": fmt_time(h.get("last_seen"), tz),
                      "gap_s": h.get("gap_s"), "expected_s": h.get("expected_s"), "owner": h.get("owner")}
                     for h in hops]}


def diagnosis_text(kf: dict) -> str:
    """코드 진단 문장 한 줄(도구 진단 그대로) — 호환용. 답의 진단 줄은 path_lines 가 만든다."""
    eqp = kf.get("equipment_id") or "해당 설비"
    if not kf.get("cause_hop"):
        base = kf.get("message") or f"{eqp} 수집 경로 이상 없음."
        return base if not kf.get("as_of") or kf["as_of"] in base else f"{base} 판정 시각 {kf['as_of']}."
    parts = [kf.get("message") or f"{kf['cause_hop']} 구간 {STATE_KO.get(kf['state'], kf['state'])}."]
    if kf.get("cause_hop") not in parts[0]:
        parts.insert(0, f"원인 구간 {kf['cause_hop']}.")
    if kf.get("last_seen") and kf["last_seen"] not in parts[0]:
        parts.append(f"마지막 수신 {kf['last_seen']}.")
    elif not kf.get("last_seen") and "수신" not in parts[0]:
        parts.append("마지막 수신 기록 없음.")
    owner = kf.get("owner") or "수집 담당"
    if owner not in parts[0]:
        parts.append(f"{owner} 확인 필요.")
    return " ".join(p.strip() for p in parts)


# --------------------------------------------------------------------------- 코드 진단 줄(먼저 보냄)
def _alert_flow(alerts: list[dict], tz: str, limit: int = 2) -> str | None:
    """최근 경로 알람 전이(구조화 필드만 — 메시지 본문은 비신뢰라 쓰지 않는다)."""
    rows = [a for a in alerts if (a.get("kind") or "path") == "path"][:limit]
    if not rows:
        return None
    parts = [f"{fmt_time(a.get('at_ts'), tz) or '-'} {a.get('hop_id') or a.get('equipment_id')} "
             f"{'정상 복귀' if a.get('to_state') == 'ok' else STATE_KO.get(a.get('to_state'), a.get('to_state'))}"
             for a in reversed(rows)]
    return "- 최근 알람: " + " → ".join(parts)


def path_lines(kf: dict, alerts: list[dict], tz: str) -> list[str]:
    eqp = kf.get("equipment_id")
    cause = kf.get("cause_hop")
    state_ko = STATE_KO.get(kf["state"], kf["state"])
    as_of = f" (판정 {kf['as_of']})" if kf.get("as_of") else ""
    if cause:
        kind = KIND_KO.get(kf.get("hop_kind"), kf.get("hop_kind")) or "구간"
        owner = kf.get("owner") or "수집 서버 담당"
        lines = [f"- 상태: {eqp} {cause}({kind}) {state_ko} — {owner}{as_of}"]
    elif kf["state"] == "ok":
        lines = [f"- 상태: {eqp} 수집 경로 정상 — 원인 구간 없음{as_of}"]
    else:
        lines = [f"- 상태: {eqp} {state_ko} — {kf.get('message') or '판정 근거 부족'}{as_of}"]
    seen = " · ".join(f"{h['hop_id']} {h['last_seen'] or '기록 없음'}" for h in kf.get("hops") or [])
    lines.append(f"- 마지막 수신: {seen or '구간 정보 없음'}")
    if cause and kf.get("gap_s") is not None and kf.get("expected_s"):
        ratio = float(kf["gap_s"]) / float(kf["expected_s"])
        lines.append(f"- 근거: {cause} 경과 {_num(kf['gap_s'])}초 = 기대 주기 {_num(kf['expected_s'])}초의 "
                     f"{ratio:.0f}배 (지연 {DELAY_X}배·끊김 {DOWN_X}배 기준)")
    elif not cause and kf.get("hops"):
        gaps = [h["gap_s"] for h in kf["hops"] if h.get("gap_s") is not None]
        exps = [h["expected_s"] for h in kf["hops"] if h.get("expected_s")]
        if gaps and exps:
            lines.append(f"- 근거: 경과 {_num(min(gaps))}~{_num(max(gaps))}초, 기대 주기 {_num(min(exps))}~"
                         f"{_num(max(exps))}초의 {DELAY_X}배 미만")
    elif cause:
        lines.append(f"- 근거: {kf.get('message') or '도구 진단'}")
    if flow := _alert_flow(alerts, tz):
        lines.append(flow)
    return lines


def line_lines(summary: dict | None, problems: list[dict], tz: str) -> list[str]:
    lines = []
    if summary:
        lines.append(f"- 라인: 설비 {summary.get('equipment_total')}대 — 정상 {summary.get('normal')} · 지연 "
                     f"{summary.get('delayed')} · 끊김 {summary.get('down')} · 값 이상 {summary.get('anomaly')} "
                     f"(판정 {fmt_time(summary.get('as_of'), tz) or '-'})")
        lines.append(f"- 최대 수신 경과: {_num(summary.get('freshness_max_s'))}초 · 오늘 알람 {summary.get('alarms_today')}건")
    if problems:
        desc = ", ".join(f"{e['equipment_id']} {STATE_KO.get(e.get('state'), e.get('state'))}"
                         + (f"({(e.get('diagnosis') or {}).get('hop_id')})" if (e.get('diagnosis') or {}).get('hop_id') else "")
                         for e in problems[:4])
        lines.append(f"- 문제 설비: {desc}")
    else:
        lines.append("- 문제 설비: 없음")
    return lines


def value_alert_lines(value_alerts: list[dict], eqp: str | None, tz: str) -> list[str]:
    """값 이상 알람 줄 — /alerts 만 오면 바로 보낼 수 있는 부분(7항목, 도구 값 그대로)."""
    scope = f" ({eqp})" if eqp else ""
    lines = [f"- 값 이상 알람{scope}: {len(value_alerts)}건"]
    for a in value_alerts[:2]:
        va = a.get("value_anomaly") or {}
        cls = va.get("classification") or {}
        lines.append(f"- {a.get('equipment_id')} {fmt_time(a.get('at_ts'), tz) or '-'}: {va.get('sensor', '-')} "
                     f"{_num(va.get('value'))} (기대 {_num(va.get('expected'))}) · 규칙 {va.get('rule', '-')} · "
                     f"분류 {cls.get('label', '-')}")
        if va.get("recommended_action"):
            lines.append(f"- 권장 조치: {str(va['recommended_action'])[:80]}")
    return lines


def value_extra_lines(summary: dict | None, trend: dict | None, tz: str) -> list[str]:
    """라인 판정 누계·추세 줄 — 느린 도구(/line/summary·/trend)가 오면 이어서 보낸다."""
    lines = []
    kpi = (summary or {}).get("kpi") or {}
    if kpi.get("judged_wafers") is not None:
        lines.append(f"- 판정: 웨이퍼 {kpi.get('judged_wafers')}매 중 알람 {kpi.get('alarm_wafers', 0)}매"
                     f"{' (판정 ' + fmt_time(summary['as_of'], tz) + ')' if summary.get('as_of') else ''}")
    if trend and trend.get("points") is not None:
        pts = trend.get("points") or []
        base = trend.get("baseline") or {}
        band = (f", 기준 {_num(base.get('mean'))} ({_num(base.get('lcl'))}~{_num(base.get('ucl'))})"
                if base else ", 기준선 학습 전")
        lines.append(f"- 추세 {trend.get('equipment_id')} {trend.get('sensor_name') or trend.get('svid')} 최근 "
                     f"{len(pts)}매: 3σ 이탈 {sum(1 for p in pts if p.get('flagged'))}매{band}")
    return lines


def code_action(facts: dict) -> str:
    """코드 조치 줄 — LLM 실패·검수 실패 때 LLM 줄을 대신한다(FMC-F003-AC2)."""
    mode = facts.get("mode")
    kf = facts.get("key") or {}
    if mode == "value":
        return ("- 조치: 권장 조치대로 해당 설비 점검" if facts.get("value_alerts")
                else "- 조치: 없음 — 값 이상 알람 없음")
    if mode == "line" and not kf:
        return ("- 조치: 문제 설비 지정해 다시 질문(예: EQP-03 데이터 안 와요)" if facts.get("problems")
                else "- 조치: 없음 — 특정 설비는 번호로 질문(예: 3번 설비 데이터 안 와요)")
    if kf.get("cause_hop"):
        kind = KIND_KO.get(kf.get("hop_kind"), kf.get("hop_kind")) or "구간"
        return f"- 조치: {kf.get('owner') or '수집 서버 담당'} — {kf['cause_hop']}({kind}) 점검"
    if kf.get("state") == "ok":
        return "- 조치: 없음 — 수집 정상. 화면에 값이 없으면 설비·조회 시간 확인"
    return "- 조치: 수집 서버 담당 — 신호 기록 확인"


# --------------------------------------------------------------------------- 인용
def path_citation(path: dict, tz: str) -> dict:
    hops = path.get("hops") or []
    snippet = "; ".join(f"{h.get('hop_id')}({KIND_KO.get(h.get('hop_kind'), h.get('hop_kind'))}) "
                        f"{STATE_KO.get(h.get('state'), h.get('state'))} 마지막 {fmt_time(h.get('last_seen'), tz) or '-'}"
                        for h in hops)
    return {"id": f"{path.get('equipment_id')}#path", "source_type": "path_status",
            "title": f"{path.get('equipment_id')} 수집 경로 상태(판정 {fmt_time(path.get('as_of'), tz) or '-'})",
            "snippet": snippet[:300], "score": None}


def alert_citations(alerts: list[dict], tz: str, limit: int = 2) -> list[dict]:
    out = []
    for a in alerts[:limit]:
        va = a.get("value_anomaly") or {}
        snippet = (f"{fmt_time(a.get('at_ts'), tz) or '-'} {va.get('sensor')} {va.get('value')} 기대 {va.get('expected')} "
                   f"{va.get('rule')}" if va else f"{fmt_time(a.get('at_ts'), tz) or '-'} {str(a.get('message', ''))[:200]}")
        out.append({"id": f"alert#{a.get('alert_id')}", "source_type": "alert",
                    "title": f"{a.get('equipment_id')} 상태 전이 {a.get('from_state')}→{a.get('to_state')}",
                    "snippet": snippet[:300], "score": None})
    return out


def line_citation(summary: dict, tz: str) -> dict:
    return {"id": "line#summary", "source_type": "path_status",
            "title": f"라인 현황(판정 {fmt_time(summary.get('as_of'), tz) or '-'})",
            "snippet": (f"설비 {summary.get('equipment_total')}대 정상 {summary.get('normal')} 지연 {summary.get('delayed')} "
                        f"끊김 {summary.get('down')} 값 이상 {summary.get('anomaly')} 오늘 알람 {summary.get('alarms_today')}"),
            "score": None}


def trend_citation(trend: dict, tz: str) -> dict:
    return {"id": f"{trend.get('equipment_id')}#trend-{trend.get('svid')}", "source_type": "path_status",
            "title": f"{trend.get('equipment_id')} {trend.get('sensor_name')} 웨이퍼 추세(판정 {fmt_time(trend.get('as_of'), tz) or '-'})",
            "snippet": f"{len(trend.get('points') or [])}매, 기준선 {trend.get('baseline')}"[:300], "score": None}


# --------------------------------------------------------------------------- 도구 모음
def _problems(equipment: list[dict]) -> list[dict]:
    return [e for e in equipment if e.get("state") not in (None, "normal") or e.get("worst_state") not in (None, "ok")
            or e.get("value_alarm")]


async def _ok(deps: Deps, coro) -> dict | None:
    """보조 도구 — 실패해도 진단을 막지 않는다."""
    deps.stats["tool_calls"] += 1
    result = await coro
    return None if is_error(result) else result


async def gather(deps: Deps, question: str, eqp: str | None) -> dict | str:
    """도구를 불러 facts 를 만들고, 진단 줄을 **만들어지는 대로** citation → token 으로 보낸다(LLM 전).

    도구는 독립적인 것끼리 동시에 부른다. 값 이상 모드는 /alerts 가 오면 알람 줄을 먼저 보내고,
    느린 /line/summary·/trend(실측 5~7초)는 뒤에 이어 보낸다. 설비 없음(404)이면 답 문장(str)을 돌려준다.
    """
    tz = deps.settings.display_tz
    value_mode = bool(VALUE_CUE.search(question or ""))
    facts: dict = {"mode": "value" if value_mode else ("path" if eqp else "line"), "path": None, "alerts": [],
                   "key": {}, "summary": None, "equipment": [], "problems": [], "value_alerts": [], "trend": None,
                   "simulated": deps.settings.simulated_data, "auto_picked": None}
    lines: list[str] = []
    citations: list[dict] = []

    def send(new_lines: list[str], new_cites: list[dict]) -> None:
        # 계약 순서(agent.yaml: citation → token) — token 이 이미 나간 뒤의 citation 은 보내지 않고 기록만 한다
        if new_lines:
            emit_early([] if lines else new_cites, "\n".join(new_lines) + "\n")
            lines.extend(new_lines)
            citations.extend(new_cites)

    if not value_mode and not eqp:  # line
        summary, eq = await asyncio.gather(_ok(deps, deps.tools.get_line_summary()),
                                           _ok(deps, deps.tools.list_equipment()))
        facts["summary"] = summary
        facts["equipment"] = (eq or {}).get("items") or []
        facts["problems"] = _problems(facts["equipment"])
        if summary is None and eq is None:
            return "- 설비 번호 필요(예: EQP-03 데이터 안 와요) — 라인 현황 조회 실패"
        if len(facts["problems"]) == 1:  # 문제 설비 1대 → 그 설비 경로 진단까지
            eqp = facts["auto_picked"] = facts["problems"][0]["equipment_id"]
        line_block = (line_lines(summary, facts["problems"], tz), [line_citation(summary, tz)] if summary else [])
        if not eqp:
            send(*line_block)

    if eqp and not value_mode:  # path — 경로 상태(필수)와 알람(보조)을 동시에
        deps.stats["tool_calls"] += 1
        path, alert_result = await asyncio.gather(deps.tools.get_path_status(equipment_id=eqp),
                                                  _ok(deps, deps.tools.list_alerts(equipment_id=eqp, limit=10)))
        if is_error(path):
            if path["error"]["code"] == "NOT_FOUND":
                return f"- {eqp} 설비 없음 — 설비 ID 확인(예: EQP-03)"
            raise ToolFailure("get_path_status", path["error"])
        facts["path"], facts["alerts"] = path, (alert_result or {}).get("items") or []
        facts["key"] = kf = key_facts(path, tz)
        facts["simulated"] = bool(path.get("simulated", True)) or deps.settings.simulated_data
        path_cites = [path_citation(path, tz)] + alert_citations(
            [a for a in facts["alerts"] if (a.get("kind") or "path") == "path"], tz)
        if facts["auto_picked"]:
            send(line_block[0] + path_lines(kf, facts["alerts"], tz), path_cites + line_block[1])
        else:
            send(path_lines(kf, facts["alerts"], tz), path_cites)

    if value_mode:
        summary_task = asyncio.ensure_future(_ok(deps, deps.tools.get_line_summary()))
        try:
            alert_result = await _ok(deps, deps.tools.list_alerts(equipment_id=eqp, limit=200))
            facts["alerts"] = (alert_result or {}).get("items") or []
            # 값 이상 '발생' 행만(anomaly 로 바뀐 전이 + 7항목). 정상 복귀 행(anomaly→ok)은 세지 않는다
            facts["value_alerts"] = [a for a in facts["alerts"] if isinstance(a.get("value_anomaly"), dict)
                                     and a.get("value_anomaly").get("sensor") and a.get("to_state") != "ok"]
            send(value_alert_lines(facts["value_alerts"], eqp, tz), alert_citations(facts["value_alerts"], tz))
            first = next((a for a in facts["value_alerts"] if (a.get("value_anomaly") or {}).get("svid") is not None),
                         None)
            if first:
                facts["trend"] = await _ok(deps, deps.tools.get_trend(
                    equipment_id=first["equipment_id"], svid=int(first["value_anomaly"]["svid"]), wafers=20))
            facts["summary"] = await summary_task
        finally:
            summary_task.cancel()  # 이미 끝났으면 아무 일 없음
        extra_cites = ([line_citation(facts["summary"], tz)] if facts["summary"] else []) + \
                      ([trend_citation(facts["trend"], tz)] if facts["trend"] else [])
        send(value_extra_lines(facts["summary"], facts["trend"], tz), extra_cites)

    facts["code"] = "\n".join(lines) + "\n"
    facts["citations"] = citations[:5]
    return facts


def _llm_data(facts: dict) -> dict:
    data: dict = {"mode": facts["mode"]}
    if facts.get("path"):
        p = facts["path"]
        data["path"] = {"equipment_id": p.get("equipment_id"), "as_of": p.get("as_of"), "hops": p.get("hops"),
                        "diagnosis": p.get("diagnosis")}
    if facts.get("alerts"):
        data["recent_alerts"] = [{k: a.get(k) for k in ("equipment_id", "hop_id", "from_state", "to_state", "at_ts",
                                                       "kind", "value_anomaly")} for a in facts["alerts"][:5]]
    if facts.get("summary"):
        data["line_summary"] = {k: facts["summary"].get(k) for k in
                                ("equipment_total", "normal", "delayed", "down", "anomaly", "freshness_max_s",
                                 "alarms_today")}
    if facts.get("problems"):
        data["problem_equipment"] = [{k: e.get(k) for k in ("equipment_id", "state", "worst_state", "diagnosis")}
                                     for e in facts["problems"][:4]]
    return data


async def diag_agent(state: dict, deps: Deps) -> Command[Literal["critic", "responder"]]:
    started = node_start("diag_agent")
    question = last_user_text(state)
    eqp = (state.get("slots") or {}).get("equipment_id")
    simulated = deps.settings.simulated_data

    facts = state.get("facts") or {}
    rerun = bool(state.get("critique") and facts.get("code"))
    if not rerun:
        facts = await gather(deps, question, eqp)  # 진단 줄은 여기서 LLM 전에 이미 보냄 — 첫 token(FMC-F003-AC3)
        if isinstance(facts, str):  # 설비 없음 등 — 사실 문장 하나로 끝
            return Command(goto="responder", update={
                "draft": facts, "facts": {}, "citations": [], "simulated": simulated, "streamed": "",
                "trace": trace_entry("diag_agent", started, f"도구 결과로 바로 답: {facts}")})

    out = await call_llm(deps, alias=deps.settings.model_worker, system_prompt=SYSTEM_PROMPT,
                         user_content=(f"[질문]\n{question}\n\n[진단 — 이미 보낸 줄]\n{facts['code']}\n"
                                       f"[도구 결과]\n{wrap_untrusted('fmc-data', _llm_data(facts))}"
                                       f"{critique_block(state)}"),
                         timeout_s=deps.settings.worker_timeout_s)
    draft = as_bullets(out.text) if out.ok else code_action(facts)
    kf = facts.get("key") or {}
    return Command(goto="critic", update={
        "draft": draft, "streamed": facts["code"], "cited_early": True, "simulated": bool(facts.get("simulated", simulated)),
        "facts": facts, "citations": facts["citations"],
        "trace": trace_entry("diag_agent", started,
                             f"mode={facts['mode']} 설비={kf.get('equipment_id') or eqp or '-'}"
                             f"{'(자동 선택)' if facts.get('auto_picked') else ''} 원인={kf.get('cause_hop')} "
                             f"상태={kf.get('state')} 마지막={kf.get('last_seen')} 알람 {len(facts.get('alerts') or [])}건 "
                             f"값이상 {len(facts.get('value_alerts') or [])}건, 진단 줄 먼저 전송"
                             f"{'(되돌림 — 재사용)' if rerun else ''}, 조치={'LLM' if out.ok else '코드 폴백(' + str(out.error) + ')'}")})


TIME = re.compile(r"(?<![0-9:])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![0-9:])")  # 한글이 붙어도 잡도록 숫자 기준 경계
