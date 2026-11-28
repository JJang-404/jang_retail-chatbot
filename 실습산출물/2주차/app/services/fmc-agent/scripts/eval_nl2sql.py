"""NL2SQL 평가 — 30문항 EX(실행 정확도) 기준선 측정 (FMC-F004-AC4, W1-P4-04).

실행(서비스 폴더에서, 실DB·실모델 — 단위 테스트가 아님)
  LLM_BASE_URL=http://localhost:11434/v1 MODEL_WORKER=exaone3.5:7.8b \
  NL2SQL_PG_HOST=127.0.0.1 NL2SQL_PG_PORT=55498 NL2SQL_PG_DB=postgres FMC_RO_PASSWORD=<env 로만> \
  uv run python -m scripts.eval_nl2sql ../../tests/eval/nl2sql_q30.json <결과.json>

채점
- 생성 SQL 은 에이전트와 같은 경로(run_sql_pipeline: 생성 → 검사기 → fmc_ro 실행, 실행 오류 시 1회 재생성)로 실행한다.
- 정답 SQL 도 같은 읽기 전용 실행기(fmc_ro)로 실행한다.
- 일치 = 두 결과의 행 다중집합이 같음(행 순서 무관, 행 안 값 순서 무관, 실수 소수 4자리, 시각은 ISO 문자열).
- 보조 지표 EX_superset: 정답의 행 수가 같고 각 행의 값이 생성 결과 행 값에 모두 들어 있으면(열을 더 고른 경우) 일치.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

from app.agents.common import Deps
from app.agents.nl2sql.agent import run_sql_pipeline
from app.agents.nl2sql.catalog import load_catalog
from app.agents.nl2sql.executor import ReadOnlyExecutor
from app.config import Settings
from app.llm import GatewayLLMProvider
from app.tools.http import ToolFailure, is_error


def _norm(v) -> str:
    if isinstance(v, float):
        return f"{round(v, 4):.4f}"
    if isinstance(v, int) and not isinstance(v, bool):
        return f"{float(v):.4f}"
    return "NULL" if v is None else str(v)


def _rows(result: dict) -> list[tuple[str, ...]]:
    return [tuple(sorted(_norm(v) for v in r)) for r in result.get("rows") or []]


def same(gold: dict, pred: dict) -> bool:
    return Counter(_rows(gold)) == Counter(_rows(pred))


def superset(gold: dict, pred: dict) -> bool:
    g, p = _rows(gold), [Counter(r) for r in _rows(pred)]
    if len(g) != len(p):
        return False
    remaining = list(p)
    for row in g:
        need = Counter(row)
        hit = next((i for i, c in enumerate(remaining) if not need - c), None)
        if hit is None:
            return False
        remaining.pop(hit)
    return True


class _NoTools:
    async def get_path_status(self, **_):  # pragma: no cover - 평가에서 쓰지 않음
        raise RuntimeError("unused")

    list_alerts = search_hybrid = get_path_status


async def main(dataset: Path, out: Path) -> int:
    settings = Settings.from_env()
    executor = ReadOnlyExecutor(settings)
    deps = Deps(settings=settings, llms=GatewayLLMProvider(settings), tools=_NoTools(), executor=executor,
                catalog=load_catalog(settings.schema_catalog_path))
    data = json.loads(dataset.read_text(encoding="utf-8"))
    rows, hits, hits_sup = [], 0, 0
    started_all = time.perf_counter()
    for q in data["questions"]:
        gold = await executor.execute(q["gold_sql"])
        if is_error(gold):
            print(f"{q['id']} 정답 SQL 실행 실패: {gold['error']}", file=sys.stderr)
            return 2
        t0 = time.perf_counter()
        try:
            out_q = await run_sql_pipeline(deps, q["question"])
        except ToolFailure as exc:
            out_q = {"status": "failed", "sql": None, "result": None, "reason": str(exc), "generated": [], "db_calls": 0}
        sec = time.perf_counter() - t0
        ok = out_q["status"] == "ok" and same(gold, out_q["result"])
        ok_sup = out_q["status"] == "ok" and (ok or superset(gold, out_q["result"]))
        hits += ok
        hits_sup += ok_sup
        rows.append({"id": q["id"], "category": q["category"], "question": q["question"], "status": out_q["status"],
                     "match": ok, "match_superset": ok_sup, "seconds": round(sec, 1), "reason": out_q["reason"],
                     "generated": out_q["generated"], "executed_sql": out_q["sql"],
                     "gold_rows": gold["rows"][:5], "pred_rows": (out_q["result"] or {}).get("rows", [])[:5]})
        print(f"{q['id']} {'O' if ok else ('~' if ok_sup else 'X')} {out_q['status']:8s} {sec:5.1f}s  "
              f"{(out_q['sql'] or out_q['reason'] or '')[:110]}", flush=True)
    total = len(data["questions"])
    summary = {"n": total, "ex": round(hits / total, 3), "ex_superset": round(hits_sup / total, 3),
               "correct": hits, "correct_superset": hits_sup,
               "seconds_total": round(time.perf_counter() - started_all, 1),
               "seconds_mean": round(sum(r["seconds"] for r in rows) / total, 1),
               "model": settings.model_worker, "llm_base_url": settings.llm_base_url, "db_calls": executor.calls,
               "status": dict(Counter(r["status"] for r in rows))}
    out.write_text(json.dumps({"summary": summary, "results": rows}, ensure_ascii=False, indent=2, default=str),
                   encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2]))))
