"""W2-P2-01 FMC 데이터명세서 Excel 생성기 (정본 Markdown -> .xlsx, 그리고 정본 대조 검증).

출처(J-6): 리테일 실습 `실습산출물/2주차/app/tools/gen_data_spec_xlsx.py`(2026-11-27 시점)를 복사해 FMC 원천에 맞게 고쳤다.
          리테일 폴더는 고치지 않았다. 바뀐 점: 경로를 스크립트 위치 기준으로, 표 머리글(원천 목록·데이터 사전에 '정본 위치' 열),
          검증 항목에 계약 schema.yaml·샘플 manifest·1주차 DDL·후보 CSV 대조를 추가했다. 의존성: openpyxl==3.1.5 만(R-1).

정본과 파생물
    정본: P2_분석/W2-P2-01_데이터명세서.md   - 명세 수정은 항상 여기서 한다.
    파생: P2_분석/W2-P2-01_데이터명세서.xlsx - 이 스크립트가 만든다(손으로 고치지 않는다).

시트 6개: 개요 · 원천 목록 · 데이터 사전 · 품질 규칙 · 계보 · 변경이력
드롭다운: 데이터 사전 필수(Y/N)·민감도, 품질 규칙 기준(5종)·심각도(차단/경고)

실행 (어느 폴더에서나 된다. 경로는 이 파일 위치 기준)
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_data_spec_xlsx.py
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_data_spec_xlsx.py --verify
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_data_spec_xlsx.py --verify-only
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_data_spec_xlsx.py --negative-test
--verify 판정 (종료 코드 0 = PASS)
    Excel 을 다시 읽어 정본 Markdown 과 개수·ID·셀 내용이 같고 필수 셀 공란이 0이며,
    계약 정본(schema.yaml)·샘플 manifest·1주차 DDL·적재 후보 CSV 와 필드명·건수가 맞는지 대조한다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]  # 실습산출물/2주차
REPO = ROOT.parents[2]  # 저장소 루트
SPEC = ROOT / "P2_분석/W2-P2-01_데이터명세서.md"
OUT = ROOT / "P2_분석/W2-P2-01_데이터명세서.xlsx"
FMC = REPO / "산출물/최종/FMC"
SCHEMA = REPO / "산출물/services/fmc-simulator/contract/schema.yaml"
SAMPLE = REPO / "산출물/services/fmc-simulator/sample"
DDL_DOC = ROOT.parent / "1주차/P3_설계/W1-P3-02_데이터설계서.md"
EQP_DOC = FMC / "FMC_장비데이터_조사.md"
CSV_PATH = FMC / "FMC_자료_적재후보.csv"
GRADE_DOC = FMC / "FMC_데이터등급.md"

SHEETS = ["개요", "원천 목록", "데이터 사전", "품질 규칙", "계보", "변경이력"]
SRC_HEAD = ["원천 ID", "원천", "원천 위치", "형식", "생성 방식", "규모", "적재 대상", "업무 키", "요구(W2-P1-02)", "정본 위치"]
DICT_HEAD = ["원천 ID", "필드", "타입", "필수", "허용값·형식", "예시", "민감도", "적재 대상", "정본 위치"]
RULE_HEAD = ["규칙 ID", "기준", "대상 원천", "대상 필드", "검사식", "심각도", "임계값", "의도적 결함"]
LINE_HEAD = ["단계", "이름", "입력", "출력", "추적 키", "DAG 태스크(W2-P3-01)", "비고"]
LOG_HEAD = ["버전", "일자", "프롬프트", "내용"]
CRITERIA = ["완전성", "유효성", "일관성", "유일성", "적시성"]
SENSITIVITY = ["일반", "내부", "준식별"]
KEY_RECORDS = {"SRC-01": "trace_record", "SRC-02": "heartbeat_record", "SRC-03": "event_record"}
SAMPLE_ROWS = {"SRC-01": ("trace", "trace.jsonl"), "SRC-02": ("heartbeat", "heartbeat.jsonl"), "SRC-03": ("event", "events.jsonl")}

# ---------------------------------------------------------------- 정본(Markdown) 파싱


def table_rows(block: str) -> list[list[str]]:
    lines = [ln for ln in block.splitlines() if ln.startswith("|")]
    out = []
    for i, ln in enumerate(lines):
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if i == 0 or set("".join(cells)) <= set("-: "):
            continue
        out.append(cells)
    return out


def table_header(block: str) -> list[str]:
    first = next(ln for ln in block.splitlines() if ln.startswith("|"))
    return [c.strip() for c in first.strip().strip("|").split("|")]


def section(text: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        raise SystemExit(f"정본에서 절을 찾지 못함: {heading}")
    return m.group(1)


def first_table(block: str) -> str:
    lines, started = [], False
    for ln in block.splitlines():
        if ln.startswith("|"):
            started = True
            lines.append(ln)
        elif started:
            break
    return "\n".join(lines)


def plain(s: str) -> str:
    return re.sub(r"\*\*|`", "", s)


def parse_spec(path: Path = SPEC) -> dict:
    text = path.read_text(encoding="utf-8")
    meta = {r[0]: plain(r[1]) for r in table_rows(first_table(text.split("## 0.")[0]))}
    summary = {r[0]: plain(r[1]) for r in table_rows(first_table(section(text, "0. 요약")))}
    blocks = {
        "src": first_table(section(text, "1. 원천 목록")),
        "dict": first_table(section(text, "2. 데이터 사전")),
        "rule": first_table(section(text, "3. 품질 규칙 카탈로그")),
        "line": first_table(section(text, "4. 계보")),
        "log": first_table(section(text, "5. 변경이력")),
    }
    heads = {"src": SRC_HEAD, "dict": DICT_HEAD, "rule": RULE_HEAD, "line": LINE_HEAD, "log": LOG_HEAD}
    for k, b in blocks.items():
        if table_header(b) != heads[k]:
            raise SystemExit(f"정본 표 머리글이 규격과 다름({k}): {table_header(b)}")
    data = {k: [[plain(c) for c in r] for r in table_rows(b)] for k, b in blocks.items()}
    data["meta"], data["summary"] = meta, summary
    return data


# ---------------------------------------------------------------- 외부 정본 읽기


def parse_schema(path: Path = SCHEMA) -> dict:
    """schema.yaml 의 $defs 마다 required·properties 이름 목록만 뽑는다(들여쓰기 기준, YAML 라이브러리 없이)."""
    defs: dict[str, dict] = {}
    cur = sec = None
    in_defs = False
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.startswith("$defs:"):
            in_defs = True
            continue
        if not in_defs:
            continue
        m = re.match(r"^  (\w+):\s*$", ln)
        if m:
            cur, sec = m.group(1), None
            defs[cur] = {"required": [], "properties": []}
            continue
        if cur is None:
            continue
        m = re.match(r"^    (required|properties):\s*$", ln)
        if m:
            sec = m.group(1)
            continue
        if re.match(r"^    \S", ln):
            sec = None
            continue
        if sec == "required" and (m := re.match(r"^      - (\S+)\s*$", ln)):
            defs[cur]["required"].append(m.group(1))
        elif sec == "properties" and (m := re.match(r"^      (\w+):", ln)):
            defs[cur]["properties"].append(m.group(1))
    return defs


def group_counts(defs: dict) -> dict[str, int]:
    com = defs["common_fields"]
    cp = set(com["properties"])

    def opt(name):
        d = defs[name]
        return len(set(d["properties"]) - set(d["required"]) - cp)

    return {
        "→계약 §2 공통 필수": len(com["required"]),
        "→계약 §2 공통 선택": len(cp - set(com["required"])),
        "→계약 §3 trace 필수": len(defs["trace_record"]["required"]),
        "→계약 §3 trace 선택": opt("trace_record"),
        "→계약 §4 heartbeat 필수": len(defs["heartbeat_record"]["required"]),
        "→계약 §4-1 event 필수": len(defs["event_record"]["required"]),
        "→계약 §4-1 event 선택": opt("event_record"),
        "→계약 §6 anomaly 필드": len(defs["anomaly"]["properties"]),
    }


def source_field_sets(defs: dict) -> dict[str, set[str]]:
    cp = set(defs["common_fields"]["properties"])
    out = {sid: cp | set(defs[d]["properties"]) for sid, d in KEY_RECORDS.items()}
    out["SRC-04"] = set(defs["manifest"]["properties"]) | set(defs["anomaly"]["properties"])
    return out


def ddl_columns(name: str) -> list[str]:
    text = DDL_DOC.read_text(encoding="utf-8")
    m = re.search(rf"#### {re.escape(name)}\n(.*?)(?=\n#### |\n### |\n## |\Z)", text, re.S)
    return re.findall(r"^\| `(\w+)` \|", m.group(1), re.M) if m else []


def trace_raw_columns() -> list[str]:
    m = re.search(r"CREATE TABLE bronze\.trace_raw \((.*?)\n\);", EQP_DOC.read_text(encoding="utf-8"), re.S)
    cols = []
    for ln in (m.group(1) if m else "").splitlines():
        mm = re.match(r"^\s{2}(\w+)\s+\S", ln)
        if mm:
            cols.append(mm.group(1))
    return cols


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


# ---------------------------------------------------------------- 서식 도우미
THIN = Side(style="thin", color="999999")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
HEAD_FONT = Font(bold=True, color="FFFFFF")
WRAP = Alignment(wrap_text=True, vertical="top")


def write_table(ws, start_row: int, header: list[str], rows: list[list], widths: list[int]) -> int:
    for c, h in enumerate(header, 1):
        cell = ws.cell(row=start_row, column=c, value=h)
        cell.fill, cell.font, cell.border = HEAD_FILL, HEAD_FONT, BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r, row in enumerate(rows, start_row + 1):
        for c, v in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.border, cell.alignment = BORDER, WRAP
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = w
    return start_row + len(rows)


def finish_list_sheet(ws, header_row: int, last_row: int, ncols: int) -> None:
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(ncols)}{last_row}"


def add_list_validation(ws, values: list[str], col: str, last: int) -> None:
    dv = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=False)
    dv.add(f"{col}2:{col}{last}")
    ws.add_data_validation(dv)


# ---------------------------------------------------------------- 생성


def generate(spec_path: Path = SPEC, out: Path = OUT) -> None:
    s = parse_spec(spec_path)
    wb = Workbook()

    ws = wb.active
    ws.title = "개요"
    rows = [["문서", "FMC 데이터명세서 - 설비 데이터 수집 모니터링 코파일럿 2주차"], ["정본", spec_path.name],
            ["주의", "이 파일은 정본에서 생성한 파생물입니다. 수정은 정본에서 하고 다시 생성하세요."]]
    rows += [[k, v] for k, v in s["meta"].items()]
    rows += [[f"요약 · {k}", v] for k, v in s["summary"].items()]
    last = write_table(ws, 1, ["구분", "내용"], rows, [22, 110])
    finish_list_sheet(ws, 1, last, 2)

    ws = wb.create_sheet("원천 목록")
    last = write_table(ws, 1, SRC_HEAD, s["src"], [9, 20, 28, 9, 22, 22, 30, 14, 16, 16])
    finish_list_sheet(ws, 1, last, len(SRC_HEAD))

    ws = wb.create_sheet("데이터 사전")
    last = write_table(ws, 1, DICT_HEAD, s["dict"], [9, 24, 11, 7, 46, 28, 10, 24, 24])
    finish_list_sheet(ws, 1, last, len(DICT_HEAD))
    add_list_validation(ws, ["Y", "N"], "D", last)
    add_list_validation(ws, SENSITIVITY, "G", last)

    ws = wb.create_sheet("품질 규칙")
    last = write_table(ws, 1, RULE_HEAD, s["rule"], [9, 9, 18, 30, 64, 8, 16, 20])
    finish_list_sheet(ws, 1, last, len(RULE_HEAD))
    add_list_validation(ws, CRITERIA, "B", last)
    add_list_validation(ws, ["차단", "경고"], "F", last)

    ws = wb.create_sheet("계보")
    last = write_table(ws, 1, LINE_HEAD, s["line"], [7, 18, 30, 30, 34, 24, 40])
    finish_list_sheet(ws, 1, last, len(LINE_HEAD))

    ws = wb.create_sheet("변경이력")
    last = write_table(ws, 1, LOG_HEAD, s["log"], [8, 12, 12, 80])
    finish_list_sheet(ws, 1, last, len(LOG_HEAD))

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"생성: {out.name}  (원천 {len(s['src'])} · 필드 {len(s['dict'])} · 규칙 {len(s['rule'])} · 계보 {len(s['line'])})")


# ---------------------------------------------------------------- 검증


def sheet_rows(wb, name: str) -> list[list]:
    return [[("" if c.value is None else str(c.value)) for c in row] for row in wb[name].iter_rows(min_row=2)
            if any(c.value not in (None, "") for c in row)]


def expand_sources(text: str) -> set[str] | None:
    out: set[str] = set()
    for part in re.split(r",\s*", text):
        m = re.fullmatch(r"SRC-(\d{2})~SRC-(\d{2})", part)
        if m:
            out |= {f"SRC-{i:02d}" for i in range(int(m.group(1)), int(m.group(2)) + 1)}
        else:
            out.add(part)
    return out


def contract_checks(s: dict, res: list) -> None:
    """데이터 사전 <-> 계약 schema.yaml, 1주차 DDL, 공개 설비 SQL 초안, 후보 CSV, 등급 문서."""
    defs = parse_schema()
    gc = group_counts(defs)
    ver = re.search(r'^x-contract-version:\s*"([^"]+)"', SCHEMA.read_text(encoding="utf-8"), re.M)
    res.append(("계약 버전", "schema.yaml x-contract-version = 0.2, 명세서가 v0.2 표기", bool(ver) and ver.group(1) == "0.2" and "v0.2" in " ".join(s["meta"].values()),
                ver.group(1) if ver else "없음"))
    fsets = source_field_sets(defs)

    # (1) 계약 행: 필드명이 계약 정의에 있어야 하고, 묶음 행의 개수는 schema 와 같아야 한다
    bad_name, bad_cnt = [], []
    for sid, field, _t, _r, allowed, *_rest, loc in s["dict"]:
        if field.startswith("→"):
            n = re.match(r"\s*(\d+)개", allowed)
            if field not in gc or not n or int(n.group(1)) != gc[field]:
                bad_cnt.append(f"{sid}:{field}(명세 {n.group(1) if n else '?'} / 계약 {gc.get(field, '?')})")
        elif loc.startswith("계약") and field not in fsets.get(sid, set()):
            bad_name.append(f"{sid}:{field}")
    res.append(("계약 필드명 대조", "계약 링크 행 중 계약에 없는 필드명 0", not bad_name, str(bad_name or 0)))
    res.append(("계약 묶음 개수 대조", "→계약 행의 개수 = schema.yaml 개수", not bad_cnt, str(bad_cnt or f"{len(gc)}종 일치")))

    # (2) 1주차 DDL
    miss, extra = [], []
    for table, sid in [("bronze.trace", "SRC-01"), ("bronze.heartbeat", "SRC-02"), ("ops.alert", "SRC-09")]:
        cols = ddl_columns(table)
        have = {r[1] for r in s["dict"] if r[0] == sid}
        miss += [f"{table}.{c}" for c in cols if c not in have]
        tagged = {r[1] for r in s["dict"] if r[0] == sid and r[8] == f"W1-P3-02 {table}"}
        extra += [f"{table}.{c}" for c in tagged if c not in cols]
        if not cols:
            miss.append(f"{table}(DDL 표 없음)")
    res.append(("1주차 DDL 대조", "DDL 칼럼 전부가 사전에 있고, DDL 표기 행은 DDL에 있음", not miss and not extra, str((miss + extra) or "3개 테이블 일치")))

    # (3) 공개 설비 데이터 Bronze 초안 칼럼
    raw = trace_raw_columns()
    have = {r[1] for r in s["dict"] if r[0] == "SRC-05"}
    res.append(("공개 설비 Bronze 칼럼", "장비 조사 §6-3 SQL 칼럼 = SRC-05 필드", bool(raw) and set(raw) == have, f"SQL {len(raw)} / 사전 {len(have)}"))

    # (4) 후보 CSV
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    header = {("doc_id" if c == "id" else "file_path" if c == "path" else c) for c in rows[0].keys()}
    bad = [r[1] for r in s["dict"] if r[8] == "후보 CSV" and r[1] not in header]
    res.append(("후보 CSV 필드명", "'후보 CSV' 표기 행의 필드가 CSV 열(id->doc_id, path->file_path)에 있음", not bad, str(bad or 0)))
    enum_bad = []
    for col in ["source_type", "license_mark", "text_layer", "fmc_tier", "decision"]:
        cell = next(r[4] for r in s["dict"] if r[0] == "SRC-06" and r[1] == col)
        if col == "license_mark":  # 후보 CSV 는 '쉼표로 겹친' 값이 있어 낱개로 나눠 본다
            vals = {v.strip() for x in {r[col] for r in rows} for v in x.split(",")}
        else:
            vals = {r[col] for r in rows}
        enum_bad += [f"{col}:{v}" for v in vals if v.split("(")[0] not in cell and v not in cell]
    res.append(("후보 CSV 허용값 포괄", "CSV에 나오는 값이 사전 허용값 칸에 모두 언급됨", not enum_bad, str(enum_bad or 0)))
    src06 = next(r for r in s["src"] if r[0] == "SRC-06")
    n_csv = len(rows)
    res.append(("문서 후보 건수", "원천 목록 '후보 N건' = CSV 행 수", f"후보 {n_csv}건" in src06[5], f"CSV {n_csv}"))
    blank_id = sum(1 for r in rows if r["id"].strip() in ("", "-"))
    res.append(("후보 CSV 문서 ID 공란", "정보: doc_id 가 비어 있는 행(보정 필요)", True, f"{blank_id}건"))
    grade = GRADE_DOC.read_text(encoding="utf-8")
    res.append(("등급 값 근거", "등급 문서에 source_grade·share_grade·팀내·발표가 있음", all(w in grade for w in ["source_grade", "share_grade", "팀내", "발표"]), "OK"))


def sample_checks(s: dict, res: list) -> None:
    """샘플 manifest <-> 실제 파일 <-> 명세서 숫자, 그리고 DQ 규칙이 실제 샘플에서 성립하는지."""
    defs = parse_schema()
    man = json.loads((SAMPLE / "manifest.json").read_text(encoding="utf-8"))
    out_map = {o["file"]: o for o in man["outputs"]}
    bad, recs = [], []
    for sid, (rtype, fname) in SAMPLE_ROWS.items():
        o = out_map[fname]
        lines = read_jsonl(SAMPLE / fname)
        sha_ok = hashlib.sha256((SAMPLE / fname).read_bytes()).hexdigest() == o["sha256"]
        cell = next(r[5] for r in s["src"] if r[0] == sid)
        m = re.search(r"샘플 ([\d,]+)행", cell)
        spec_n = int(m.group(1).replace(",", "")) if m else -1
        if not (o["rows"] == len(lines) == spec_n and sha_ok):
            bad.append(f"{fname}: manifest {o['rows']} / 파일 {len(lines)} / 명세서 {spec_n} / 해시 {'일치' if sha_ok else '불일치'}")
        for r in lines:
            r["_t"] = rtype
        recs += lines
    tot = sum(o["rows"] for o in man["outputs"])
    res.append(("샘플 건수 대조", "명세서 = manifest = 실제 줄 수·해시", not bad, str(bad or f"trace {out_map['trace.jsonl']['rows']:,} · heartbeat {out_map['heartbeat.jsonl']['rows']:,} · event {out_map['events.jsonl']['rows']:,} (합 {tot:,})")))

    cnt = Counter(r["collect_id"] for r in recs)
    dup = sum(1 for v in cnt.values() if v > 1)
    seq = defaultdict(list)
    for r in recs:
        seq[(r["equipment_id"], r["collector_id"])].append(r["collector_seq"])
    gaps = [k for k, v in seq.items() if sorted(v) != list(range(1, len(v) + 1))]
    comp = sum(1 for r in recs if r["collect_id"] != f"{r['equipment_id']}:{r['collector_id']}:{r['collector_seq']:012d}")
    order = sum(1 for r in recs if r["event_ts"] > r["sent_ts"])
    sim = sum(1 for r in recs if r["is_simulated"] != (r["source"]["kind"] == "simulator") or not r["is_simulated"])
    copied = sum(1 for r in recs if r.get("received_ts_basis") == "copied")
    nulls = sum(1 for r in recs if r["_t"] == "trace" and r["value"] is None)
    ntrace = sum(1 for r in recs if r["_t"] == "trace")
    fld = 0
    for r in recs:
        d = defs[KEY_RECORDS[next(k for k, (t, _) in SAMPLE_ROWS.items() if t == r["_t"])]]
        allowed = set(d["properties"]) | set(defs["common_fields"]["properties"])
        need = set(d["required"]) | set(defs["common_fields"]["required"])
        keys = {k for k in r if k != "_t"}
        if not need <= keys or not keys <= allowed:
            fld += 1
    ok = dup == 0 and not gaps and comp == 0 and order == 0 and sim == 0 and copied == 0 and fld == 0
    res.append(("샘플에서 DQ 규칙 실측", "DQ-01·04·07~09·15 해당 위반 0 (중복·번호 빈칸·ID 조합·시각 순서·가상 표시·필드 집합)", ok,
                f"중복 {dup} · 번호 빈칸 {len(gaps)} · ID 불일치 {comp} · 시각 역전 {order} · 가상 표시 위반 {sim} · copied {copied} · 필드 집합 위반 {fld}"))
    res.append(("샘플 trace 값 null 비율", "정보: DQ-05·06 경고 1% / 차단 초과 기준", nulls / ntrace <= 0.01, f"{nulls}/{ntrace} = {nulls / ntrace:.2%}"))

    # heartbeat 간격 규칙(DQ-21·22) - 정보로 센다
    series = defaultdict(list)
    for r in recs:
        if r["_t"] == "heartbeat":
            series[(r["equipment_id"], r["hop_id"], r["hb_kind"], r["expected_interval_s"])].append(datetime.fromisoformat(r["received_ts"].replace("Z", "+00:00")))
    late = cut = 0
    for (*_k, exp), ts in series.items():
        ts.sort()
        for a, b in zip(ts, ts[1:]):
            ratio = (b - a).total_seconds() / exp
            if ratio > 5:
                cut += 1
            elif ratio > 2:
                late += 1
    n_out = sum(1 for a in man["anomalies"] if a["type"] == "outage")
    n_del = sum(1 for a in man["anomalies"] if a["type"] == "delay")
    res.append(("heartbeat 간격 규칙 실측", f"정보: 정답표 끊김 {n_out}·지연 {n_del}건 ↔ 간격 > 5배 / 2~5배 구간 수", cut >= 1, f"> 5배 {cut}건 · 2~5배 {late}건"))


def verify(xlsx: Path = OUT, spec_path: Path = SPEC, quiet: bool = False) -> int:
    s = parse_spec(spec_path)
    wb = load_workbook(xlsx)
    res = []

    res.append(("시트 6개·이름", "개요·원천 목록·데이터 사전·품질 규칙·계보·변경이력", wb.sheetnames == SHEETS, ", ".join(wb.sheetnames)))
    if wb.sheetnames != SHEETS:
        return report(res, wb, quiet)

    heads_ok = all([c.value for c in wb[n][1]][: len(h)] == h for n, h in
                   [("원천 목록", SRC_HEAD), ("데이터 사전", DICT_HEAD), ("품질 규칙", RULE_HEAD), ("계보", LINE_HEAD), ("변경이력", LOG_HEAD)])
    res.append(("머리글 규격", "5개 표 머리글 = 정본", heads_ok, "OK" if heads_ok else "불일치"))

    src_x, dict_x = sheet_rows(wb, "원천 목록"), sheet_rows(wb, "데이터 사전")
    rule_x, line_x, log_x = sheet_rows(wb, "품질 규칙"), sheet_rows(wb, "계보"), sheet_rows(wb, "변경이력")

    res.append(("원천 개수·ID", f"정본 {len(s['src'])}", [r[0] for r in src_x] == [r[0] for r in s["src"]], f"Excel {len(src_x)}"))
    res.append(("필드 개수", f"정본 {len(s['dict'])}", len(dict_x) == len(s["dict"]), f"Excel {len(dict_x)}"))
    per_md, per_x = Counter(r[0] for r in s["dict"]), Counter(r[0] for r in dict_x)
    res.append(("원천별 필드 수", "원천마다 정본과 같음", per_md == per_x, ", ".join(f"{k[-2:]}:{per_x.get(k, 0)}" for k in sorted(per_md))))
    pairs_md, pairs_x = {(r[0], r[1]) for r in s["dict"]}, {(r[0], r[1]) for r in dict_x}
    res.append(("(원천, 필드) 집합", "정본과 같음·중복 없음", pairs_md == pairs_x and len(pairs_x) == len(dict_x), f"차이 {sorted(pairs_md ^ pairs_x) or 0}"))
    res.append(("품질 규칙 개수·ID", f"정본 {len(s['rule'])}", [r[0] for r in rule_x] == [r[0] for r in s["rule"]], f"Excel {len(rule_x)}"))
    res.append(("계보 단계", f"정본 {len(s['line'])}", [r[0] for r in line_x] == [r[0] for r in s["line"]], f"Excel {len(line_x)}"))
    res.append(("변경이력", f"정본 {len(s['log'])}", [r[0] for r in log_x] == [r[0] for r in s["log"]], f"Excel {len(log_x)}"))

    blanks = []
    for name, rows, head in [("원천 목록", src_x, SRC_HEAD), ("데이터 사전", dict_x, DICT_HEAD), ("품질 규칙", rule_x, RULE_HEAD),
                             ("계보", line_x, LINE_HEAD), ("변경이력", log_x, LOG_HEAD)]:
        for r in rows:
            for i, h in enumerate(head):
                if i >= len(r) or r[i].strip() == "":
                    blanks.append(f"{name}:{r[0] or '?'}:{h}")
    res.append(("필수 셀 공란", "0", not blanks, str(blanks[:5] or 0) + (f" 외 {len(blanks) - 5}" if len(blanks) > 5 else "")))

    diff = []
    for name, rows, md in [("원천 목록", src_x, s["src"]), ("데이터 사전", dict_x, s["dict"]), ("품질 규칙", rule_x, s["rule"]), ("계보", line_x, s["line"])]:
        for a, b in zip(rows, md):
            if a[: len(b)] != b:
                diff.append(f"{name}:{b[0]}")
    res.append(("셀 내용 = 정본", "불일치 0", not diff, str(diff[:5] or 0)))

    # 교차 참조
    src_ids = {r[0] for r in s["src"]}
    no_field = sorted(src_ids - set(per_md))
    res.append(("원천마다 필드 1개 이상", "0개인 원천 없음", not no_field, str(no_field or 0)))
    fields_by_src = defaultdict(set)
    for r in s["dict"]:
        fields_by_src[r[0]].add(r[1])
    key_miss = [f"{r[0]}:{k}" for r in s["src"] for k in re.split(r"\s*\+\s*", r[7]) if k not in fields_by_src[r[0]]]
    res.append(("업무 키 ⊂ 데이터 사전", "누락 0", not key_miss, str(key_miss or 0)))
    schema_props = {p for d in parse_schema().values() for p in d["properties"]}
    bad_target, bad_field = [], []
    for r in s["rule"]:
        t = expand_sources(r[2])
        if not t <= src_ids:
            bad_target.append(f"{r[0]}:{sorted(t - src_ids)}")
            continue
        known = set().union(*(fields_by_src[x] for x in t)) | schema_props | {"전 필드"}
        bad_field += [f"{r[0]}:{f}" for f in re.split(r",\s*", r[3]) if f not in known]
    res.append(("규칙 대상 원천 존재", "없는 원천 0", not bad_target, str(bad_target or 0)))
    res.append(("규칙 대상 필드 존재", "사전·계약에 없는 필드 0", not bad_field, str(bad_field or 0)))
    crit = Counter(r[1] for r in s["rule"])
    sev = Counter(r[5] for r in s["rule"])
    res.append(("품질 기준 5종", "5종 모두 규칙 1개 이상, 심각도는 차단·경고만",
                all(crit[c] >= 1 for c in CRITERIA) and set(crit) <= set(CRITERIA) and set(sev) <= {"차단", "경고"},
                ", ".join(f"{c}:{crit[c]}" for c in CRITERIA) + f" / 차단 {sev['차단']}·경고 {sev['경고']}"))
    defects = [r[7] for r in s["rule"] if r[7] != "-"]
    need = ["재전송 중복 2%", "trace 값 null 1%", "계약 위반", "끊김", "지연"]
    res.append(("의도적 결함 대응", "재전송·null·계약 위반·끊김·지연이 모두 규칙에 매핑", all(any(n in d for d in defects) for n in need), "; ".join(defects)))

    lines_keys = " ".join(r[4] for r in s["line"])
    res.append(("계보 추적 키", "collect_id·doc_id·chunk_id·content_hash 모두 등장", all(k in lines_keys for k in ["collect_id", "doc_id", "chunk_id", "content_hash"]), "OK"))

    summ = " ".join(s["summary"].values())
    man = json.loads((SAMPLE / "manifest.json").read_text(encoding="utf-8"))
    rows_by = {o["record_type"]: o["rows"] for o in man["outputs"]}
    want = [f"{len(s['src'])}개", f"필드 {len(s['dict'])}개", f"차단 {sev['차단']}", f"경고 {sev['경고']}", f"{len(s['line'])}단계",
            f"trace {rows_by['trace']:,}", f"heartbeat {rows_by['heartbeat']:,}", f"event {rows_by['event']:,}"]
    miss = [w for w in want if w not in summ]
    res.append(("§0 요약 수치 = 표·샘플", "원천·필드·차단·경고·계보·샘플 건수 일치", not miss, str(miss or "OK")))

    contract_checks(s, res)
    sample_checks(s, res)

    dvs = [(dv.formula1, str(dv.sqref)) for n in ("데이터 사전", "품질 규칙") for dv in wb[n].data_validations.dataValidation]
    want_dv = [("Y,N", "D"), ("일반,내부,준식별", "G"), ("완전성", "B"), ("차단,경고", "F")]
    has = [any(w in f and sq.startswith(c) for f, sq in dvs) for w, c in want_dv]
    res.append(("드롭다운 4종", "필수·민감도·기준·심각도", all(has), str(dvs)))
    ws = wb["데이터 사전"]
    res.append(("머리글 고정·필터", "데이터 사전", ws.freeze_panes == "A2" and bool(ws.auto_filter.ref), f"{ws.freeze_panes} / {ws.auto_filter.ref}"))
    return report(res, wb, quiet)


def report(res, wb, quiet: bool) -> int:
    ok_all = all(r[2] for r in res)
    if not quiet:
        print("| 검증 항목 | 기준 | 결과 | 값 |\n|---|---|---|---|")
        for n, rule, ok, v in res:
            print(f"| {n} | {rule} | {'PASS' if ok else 'FAIL'} | {v} |")
        print("\n| 시트 | 행 수(머리글 포함, 사용 영역) | 열 수 |\n|---|---|---|")
        for name in wb.sheetnames:
            print(f"| {name} | {wb[name].max_row} | {wb[name].max_column} |")
        print(f"\n종합: {'PASS' if ok_all else 'FAIL'}")
    else:
        failed = [n for n, _, ok, _ in res if not ok]
        print(f"  -> 판정 {'PASS' if ok_all else 'FAIL'}" + (f" (실패: {', '.join(failed)})" if failed else ""))
    return 0 if ok_all else 1


def negative_test() -> int:
    """망가뜨린 사본을 verify 가 FAIL 로 잡는지 확인한다(검증기가 실제로 잡는지)."""
    generate()
    cases = []
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        # 1) Excel 셀을 비운다(openpyxl: ws.cell(value=None)은 덮어쓰지 않으므로 .value 에 직접 대입)
        p = td / "blank_cell.xlsx"
        shutil.copy(OUT, p)
        wb = load_workbook(p)
        wb["데이터 사전"].cell(row=2, column=DICT_HEAD.index("예시") + 1).value = None
        wb.save(p)
        print("부정 시험 1: 데이터 사전 첫 행 '예시' 셀 비움")
        cases.append(verify(p, quiet=True) == 1)
        # 2) 품질 규칙 마지막 행 삭제
        p = td / "drop_rule.xlsx"
        shutil.copy(OUT, p)
        wb = load_workbook(p)
        ws = wb["품질 규칙"]
        ws.delete_rows(ws.max_row, 1)
        wb.save(p)
        print("부정 시험 2: 품질 규칙 마지막 행 삭제")
        cases.append(verify(p, quiet=True) == 1)
        # 3) 정본 불일치: 명세서의 계약 필드명 1개를 틀리게 고친 사본
        text = SPEC.read_text(encoding="utf-8")
        for label, old, new in [("계약 필드명 svid -> svidx", "| SRC-01 | svid |", "| SRC-01 | svidx |"),
                                ("샘플 건수 6,056 -> 3,832(계약 §8의 낡은 값)", "샘플 6,056행", "샘플 3,832행")]:
            assert old in text, old
            sp, xp = td / "spec.md", td / "x.xlsx"
            sp.write_text(text.replace(old, new, 1), encoding="utf-8")
            generate(sp, xp)
            print(f"부정 시험 3: 정본 사본에서 {label}")
            cases.append(verify(xp, sp, quiet=True) == 1)
    ok = all(cases)
    print(f"부정 시험: {sum(cases)}/{len(cases)} 검출 -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="FMC 데이터명세서 Excel 생성/검증")
    ap.add_argument("--verify", action="store_true", help="생성 후 다시 읽어 정본과 대조")
    ap.add_argument("--verify-only", action="store_true", help="생성하지 않고 기존 Excel만 대조(손 수정 감지)")
    ap.add_argument("--xlsx", type=Path, default=OUT, help="--verify-only 로 대조할 Excel 경로")
    ap.add_argument("--negative-test", action="store_true", help="망가뜨린 사본을 verify 가 FAIL 로 잡는지 확인")
    args = ap.parse_args()
    if args.negative_test:
        return negative_test()
    if args.verify_only:
        return verify(args.xlsx)
    generate()
    return verify() if args.verify else 0


if __name__ == "__main__":
    sys.exit(main())
