"""상태 전이 알람(FMC-F001-AC4) — 원인 구간 판정이 바뀔 때 ops.alert에 5항목(설비·구간·이전·이후·시각)을 남긴다.

트레이서 replay.run의 알림 규칙(진단이 바뀔 때만, pending이면 미룸)을 따르되, 갭 G-7(제안 P-2)을 이 서비스에서 고쳤다.
  트레이서: 복귀 알람에서 hop_id를 비우고 from_state에 "구간:상태"를 넣었다 → 5항목이 칼럼으로 바로 안 나온다.
  여기서:  구간마다 "원인 알람 상태"(그 구간이 원인으로 지목되면 그 상태, 아니면 ok)의 전이를 한 행씩 남긴다.
    · (A, s1) → (A, s2)       : A s1→s2 한 행 (예: 지연 → 끊김)
    · (A, s1) → (B, s2), A≠B  : A s1→ok("원인 해제"), B ok→s2 두 행(같은 시각)
    · (A, s) → 정상           : A s→ok 한 행
  hop_id는 늘 채우고 from_state·to_state는 상태 값(ok·delayed·down)만 쓴다.
출처(J-6 복사 후 수정): 산출물/services/fmc-tracer/src/fmc_tracer/replay.py run() 알림 부분.
"""

from __future__ import annotations

from datetime import datetime

from .judge import OK, PENDING, Diagnosis


def transition_rows(t: datetime, eq: str, prev: tuple[str | None, str], d: Diagnosis,
                    labels: dict[str, str]) -> list[dict]:
    if d.state == PENDING or (d.hop_id, d.state) == prev:
        return []
    a, sa = prev
    rows = []

    def row(hop, frm, to, msg):
        rows.append({"at_ts": t, "equipment_id": eq, "hop_id": hop, "from_state": frm, "to_state": to, "message": msg})

    if a is not None and a == d.hop_id:
        row(a, sa, d.state, d.message)
        return rows
    if a is not None:
        why = f"원인 구간이 {d.hop_id}로 바뀜" if d.hop_id else "정상으로 돌아옴"
        row(a, sa, OK, f"{eq}의 {a}({labels.get(a, a)}) 구간 {why}")
    if d.hop_id is not None:
        row(d.hop_id, OK, d.state, d.message)
    return rows


class AlertRecorder:
    """설비별 마지막 원인 판정을 기억하고 바뀐 만큼 행을 만든다. 처음 상태는 (None, ok) — 트레이서와 같음."""

    def __init__(self):
        self.last: dict[str, tuple[str | None, str]] = {}

    def observe(self, t: datetime, eq: str, d: Diagnosis, labels: dict[str, str]) -> list[dict]:
        prev = self.last.get(eq, (None, OK))
        rows = transition_rows(t, eq, prev, d, labels)
        if rows:
            self.last[eq] = (d.hop_id, d.state)
        return rows


# ---- 값 이상 알람(W1-P3-06, 0.3.0 계통별) ----
# ops.alert에는 값 이상 칼럼이 없다(데이터설계서 갭 G-6, DDL은 이 작업 범위 밖). 그래서 한 행으로 이렇게 싣는다:
#   hop_id = 'VALUE'(구간 대신 '값' 표시), from_state·to_state = ok ↔ anomaly(그 계통 값 상태 전이),
#   message = JSON {"kind":"value","group":계통,"text":사람이 읽는 한 줄,"items":7항목 + group·since·affected_wafers}
#   — 조회 API가 풀어 value_anomaly로 돌려준다.
# W1-P3-06 Q: 값 상태 전이는 센서 계통(rf·gas·thermal·vacuum·oes)마다 따로 — 정상 → 그 계통 첫 알람 웨이퍼에서 anomaly 1행,
# 그 계통 알람 없는 웨이퍼가 연속 recover_k매면 ok 1행(웨이퍼마다 쌓지 않는다). 한 장비에 계통 여러 개가 동시에 anomaly일 수 있다.
# 계통을 message JSON 맨 앞 "group"에 두므로 repo.last_alert_states가 (설비, VALUE, 계통)마다 마지막 행을 고른다.
# 0.2.0 행(group 없음)은 7항목 대표 센서의 계통으로 본다(value_group).
import json  # noqa: E402

from .value_model import GROUP_LABEL, GROUP_OF  # noqa: E402

VALUE_HOP = "VALUE"
VALUE_OK, VALUE_ANOMALY = "ok", "anomaly"
RULE_TEXT = {"sigma5_single": "5σ 단일", "sigma4_double": "4σ 2개 센서", "ewma": "EWMA", "run": "연속 N매"}


def value_alert_row(t: datetime, eq: str, to_state: str, items: dict | None, group: str | None = None) -> dict:
    group = group or (items or {}).get("group")
    tag = f"({GROUP_LABEL.get(group, group)})" if group else ""
    if to_state == VALUE_ANOMALY and items:
        text = (f"{eq} 값 이상{tag} — {items['classification']['label']} · {items['sensor']} {items['value']}"
                f"(기대 {items['expected']}) · {RULE_TEXT.get(items['rule'], items['rule'])} · {items['recommended_action']}")
        frm = VALUE_OK
    else:
        text, frm = f"{eq} 값 정상으로 돌아옴{tag}", VALUE_ANOMALY
    msg = json.dumps({"kind": "value", "group": group, "text": text, "items": items}, ensure_ascii=False)
    return {"at_ts": t, "equipment_id": eq, "hop_id": VALUE_HOP, "from_state": frm, "to_state": to_state, "message": msg}


def parse_value_message(message) -> dict:
    """VALUE 행 message(JSON) → dict. 못 읽으면 {}."""
    if not isinstance(message, str) or not message.startswith("{"):
        return {}
    try:
        m = json.loads(message)
    except ValueError:
        return {}
    return m if isinstance(m, dict) else {}


def value_group(m: dict) -> str | None:
    """VALUE 행 message dict의 계통. 0.2.0 행(group 없음)은 7항목 대표 센서(svid)의 계통, 그것도 없으면 None."""
    g = m.get("group") or (m.get("items") or {}).get("group")
    if g:
        return g
    sv = (m.get("items") or {}).get("svid")
    return GROUP_OF.get(int(sv)) if sv is not None else None


def decode_alert(row: dict) -> dict:
    """ops.alert 행 → API 항목. 값 이상 행이면 message를 사람 문장으로, 7항목을 value_anomaly로(group 포함)."""
    out = {**row, "kind": "path"}
    if row.get("hop_id") == VALUE_HOP and str(row.get("message", "")).startswith("{"):
        m = parse_value_message(row["message"])
        if not m:
            return out
        out["kind"] = "value"
        out["message"] = m.get("text", "")
        if m.get("items"):
            va = dict(m["items"])
            g = value_group(m)
            if g and not va.get("group"):
                va["group"] = g
            out["value_anomaly"] = va
    return out


def value_states(rows: list[dict]) -> dict[str, dict[str, dict]]:
    """repo.last_alert_states 행 중 VALUE 행 → {설비: {계통: 마지막 행 + "msg"(풀어 둔 message)}}.
    0.2.0 행(group 없음)은 대표 센서의 계통으로 보고, 같은 계통에 더 새 행이 있으면 그것을 쓴다. 계통을 모르는 행(0.2.0 복귀 행)은 뺀다."""
    out: dict[str, dict[str, dict]] = {}
    for a in rows:
        if a.get("hop_id") != VALUE_HOP:
            continue
        m = parse_value_message(a.get("message"))
        g = a.get("group") or value_group(m)
        if g is None:
            continue
        per = out.setdefault(a["equipment_id"], {})
        cur = per.get(g)
        if cur is None or a["at_ts"] > cur["at_ts"] or (a["at_ts"] == cur["at_ts"] and a.get("group")):
            per[g] = {**a, "group": g, "msg": m}
    return out
