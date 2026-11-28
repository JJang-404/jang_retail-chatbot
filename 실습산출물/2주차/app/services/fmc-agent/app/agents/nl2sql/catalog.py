"""스키마 카탈로그 — 읽기와 프롬프트용 문자열 만들기.

카탈로그 정본은 `app/platform/data/postgres/schema_catalog.json`(W1-P3-02). 이미지 안에서도 읽도록 같은 파일을
`app/agents/nl2sql/schema_catalog.json` 에 복사해 두었고, `app/tests/test_nl2sql.py::test_catalog_copy_in_sync` 가
두 파일이 글자 그대로 같은지 검사한다(J-5 — 내용을 고치지 않는다).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=4)
def load_catalog(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def render_catalog(catalog: dict, with_examples: bool = True) -> str:
    """LLM 프롬프트에 넣는 짧은 카탈로그(허용 테이블만)."""
    lines: list[str] = []
    for table in catalog.get("tables", []):
        lines.append(f"테이블 {table['name']} — {table.get('description', '')}")
        for col in table.get("columns", []):
            ex = f" 예: {col['example']}" if "example" in col else ""
            lines.append(f"  - {col['name']} {col['type']}: {col.get('description', '')}{ex}")
        for key in (table.get("jsonb_keys") or {}).get("record", []):
            note = f" ({key['note']})" if key.get("note") else ""
            lines.append(f"  - record->>'{key['key']}' ({key['type']}) 예: {key.get('example')}{note}")
        for name, values in (table.get("value_sets") or {}).items():
            lines.append(f"  · 값 목록 {name}: {json.dumps(values, ensure_ascii=False)}")
    lines.append("시간 규칙:")
    lines += [f"  - {r}" for r in catalog.get("time_rules", [])]
    lines.append("아직 답할 수 없는 질문:")
    lines += [f"  - {n['question_pattern']}: {n['reason']}" for n in catalog.get("not_answerable_yet", [])]
    if with_examples:
        lines.append("예시:")
        for ex in catalog.get("examples", []):
            if ex.get("sql"):
                lines.append(f"  질문: {ex['question']}\n  SQL: {ex['sql']}")
    return "\n".join(lines)
