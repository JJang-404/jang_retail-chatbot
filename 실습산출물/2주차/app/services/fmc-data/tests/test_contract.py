"""계약 대조 — P3_설계/api/fmc-data.yaml 의 경로·메서드·operationId·응답 코드와 앱 명세(app.openapi())·실제 응답 스키마.

대조표(엔드포인트 | 계약 | 구현 | 일치)는 -s 로 보거나 FMC_CONTRACT_REPORT 경로에 Markdown으로 쓴다.
"""

import os
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from fmc_data.config import Settings
from fmc_data.main import API_VERSION, create_app
from tests.conftest import CONTRACT
from tests.fakes import FixedClock
from tests.openapi_check import iter_operations, validate


@pytest.fixture(scope="module")
def spec():
    if not CONTRACT.exists():
        pytest.skip(f"계약 없음: {CONTRACT}")
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@pytest.fixture()
def app(replayed):
    sim, repo, _ = replayed
    return create_app(Settings(), repo, FixedClock(sim.start + timedelta(seconds=295)))


def _ops(s):
    return {(m.upper(), p): op for m, p, op in iter_operations(s)}


def test_경로_메서드_operationId_버전이_계약과_같다(spec, app):
    want, got = _ops(spec), _ops(app.openapi())
    rows = []
    for key in sorted(set(want) | set(got), key=lambda k: k[1]):
        w, g = want.get(key), got.get(key)
        same = bool(w and g and w.get("operationId") == g.get("operationId"))
        rows.append((f"{key[0]} {key[1]}", w.get("operationId") if w else "(없음)", g.get("operationId") if g else "(없음)", same))
    table = ["| 엔드포인트 | 계약 | 구현 | 일치 |", "|---|---|---|---|"]
    table += [f"| `{e}` | {c} | {i} | {'O' if s else 'X'} |" for e, c, i, s in rows]
    print("\n" + "\n".join(table))
    if os.environ.get("FMC_CONTRACT_REPORT"):
        Path(os.environ["FMC_CONTRACT_REPORT"]).write_text("\n".join(table) + "\n", encoding="utf-8")
    assert all(r[3] for r in rows), [r for r in rows if not r[3]]
    assert spec["info"]["version"] == API_VERSION == app.openapi()["info"]["version"]


def test_구현_응답코드는_계약에_있는_코드뿐(spec, app):
    want, got = _ops(spec), _ops(app.openapi())
    for key, op in got.items():
        extra = set(op["responses"]) - set(want[key]["responses"])
        assert not extra, f"{key}: 계약에 없는 응답 코드 {extra}"


CALLS = [
    ("GET", "/api/fmc/equipment", "/api/fmc/equipment", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/path", "/api/fmc/equipment/EQP-03/path", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/path", "/api/fmc/equipment/EQP-99/path", 404),
    ("GET", "/api/fmc/equipment/{equipmentId}/path", "/api/fmc/equipment/x/path", 400),
    ("GET", "/api/fmc/equipment/{equipmentId}/judgement", "/api/fmc/equipment/EQP-07/judgement", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/judgement", "/api/fmc/equipment/EQP-03/judgement", 200),
    ("GET", "/api/fmc/alerts", "/api/fmc/alerts?equipment_id=EQP-03&limit=5", 200),
    ("GET", "/api/fmc/alerts", "/api/fmc/alerts?limit=0", 400),
    ("GET", "/healthz", "/healthz", 200),
    # W1-P3-06 (0.2.0)
    ("GET", "/api/fmc/line/summary", "/api/fmc/line/summary", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/sensors", "/api/fmc/equipment/EQP-07/sensors", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/sensors", "/api/fmc/equipment/EQP-99/sensors", 404),
    ("GET", "/api/fmc/equipment/{equipmentId}/trend", "/api/fmc/equipment/EQP-07/trend?svid=2001", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/trend", "/api/fmc/equipment/EQP-07/trend?svid=1011&mode=raw&stat=max", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/trend", "/api/fmc/equipment/EQP-07/trend", 400),
    ("GET", "/api/fmc/equipment/{equipmentId}/wafers/{waferId}/trace",
     "/api/fmc/equipment/EQP-07/wafers/LOT-07-0001-W05/trace?svid=2001&mode=raw", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/wafers/{waferId}/trace",
     "/api/fmc/equipment/EQP-07/wafers/LOT-07-0001-W05/trace?svid=2001", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/wafers/{waferId}/trace",
     "/api/fmc/equipment/EQP-07/wafers/LOT-99-W01/trace?svid=2001", 404),
    ("GET", "/api/fmc/tttm", "/api/fmc/tttm?svid=1010", 200),
    ("GET", "/api/fmc/preprocess/config", "/api/fmc/preprocess/config", 200),
    ("PUT", "/api/fmc/preprocess/config", "/api/fmc/preprocess/config", 200),
    ("PUT", "/api/fmc/preprocess/config", "/api/fmc/preprocess/config#bad", 400),
    ("POST", "/api/fmc/sql", "/api/fmc/sql", 400),
    ("GET", "/api/fmc/sql/examples", "/api/fmc/sql/examples?kind=sql", 200),
    ("GET", "/api/fmc/alerts", "/api/fmc/alerts?run_id=sample", 200),
    # W1-P3-06 T (0.3.0 수집 로그)
    ("GET", "/api/fmc/logs", "/api/fmc/logs?run_id=sample&limit=50", 200),
    ("GET", "/api/fmc/logs", "/api/fmc/logs?equipment_id=EQP-03&source=alert&level=alarm&q=LINK", 200),
    ("GET", "/api/fmc/logs", "/api/fmc/logs?limit=301", 400),
    # W1-P3-06 K
    ("GET", "/api/fmc/equipment/{equipmentId}/snapshot", "/api/fmc/equipment/EQP-07/snapshot", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/snapshot", "/api/fmc/equipment/EQP-03/snapshot", 200),
    ("GET", "/api/fmc/equipment/{equipmentId}/snapshot", "/api/fmc/equipment/EQP-99/snapshot", 404),
    ("GET", "/api/fmc/equipment/{equipmentId}/snapshot", "/api/fmc/equipment/x/snapshot", 400),
]

BODIES = {"/api/fmc/preprocess/config": {"settle_s": 2, "summary": ["mean", "slope"]},
          "/api/fmc/preprocess/config#bad": {"steps": []},
          "/api/fmc/sql": {"sql": "DELETE FROM ops.alert"}}


@pytest.mark.parametrize("method,path,url,code", CALLS)
def test_실제_응답이_계약_스키마를_지킨다(spec, app, method, path, url, code):
    body = BODIES.get(url)
    r = TestClient(app).request(method, url.split("#")[0], json=body) if body is not None \
        else TestClient(app).request(method, url)
    assert r.status_code == code
    resp = spec["paths"][path][method.lower()]["responses"][str(code)]
    if "$ref" in resp:
        node = spec
        for part in resp["$ref"][2:].split("/"):
            node = node[part]
        resp = node
    schema = resp["content"]["application/json"]["schema"]
    errs = validate(r.json(), schema, spec)
    assert not errs, errs
