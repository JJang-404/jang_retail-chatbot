"""W1-P2-02 요구사항 명세서 Excel 생성기 — FMC (정본 Markdown -> .xlsx, 그리고 역검증).

출처
    리테일 실습 `실습산출물/1주차/app/tools/gen_requirements_xlsx.py`를 복사해 FMC 입력에 맞게 고쳤다(규칙 J-6).
    그대로 쓴 것: 표 파서·서식 도우미·시트 6개 구성·드롭다운·--verify 구조.
    바꾼 것: 입력(FMC 정본 markdown 4종), FR/AC 열 구성, 추적표(AC 단위), 개수 대조(정본 직접 파싱).

정본과 파생물 (수정은 항상 정본에서 하고 다시 생성한다. Excel을 손으로 고치지 않는다)
    요구·AC(EARS)  : 산출물/sdd/01_planning/01_feature/fmc_feature_spec.md
    비기능 요구    : 산출물/sdd/01_planning/08_nonfunctional/fmc_nonfunctional.md
    구성요소·추적  : 산출물/sdd/01_planning/03_architecture/fmc_architecture.md, 산출물/sdd/04_verify/fmc_traceability_matrix.md
    우선순위·시나리오·테스트 ID : P2_분석/W1-P2-01_요구사항정본.md (§2 MoSCoW·시나리오, §6 AC별 테스트 ID)
    개요 : jang_retail-chatbot/README.md §2
    파생 : P2_분석/W1-P2-02_요구사항명세서.xlsx

시트 6개: 표지 · 개요 · 기능요구 · 비기능요구 · 추적표 · 변경이력
    기능요구 열: ID·구분·요구명·EARS 수용기준·우선순위·관련 시나리오·담당 서비스(FC-nn)·검증 방법·상태

실행 (1주차 산출물 루트 `jang_retail-chatbot/실습산출물/1주차/`에서)
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_requirements_xlsx.py            # 생성
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_requirements_xlsx.py --verify   # 생성 + 역검증
    uv run --no-project --python 3.12 --with openpyxl==3.1.5 app/tools/gen_requirements_xlsx.py --verify-only [--xlsx 경로]
--verify 판정: Excel을 다시 읽어 FR·AC·NFR 개수와 ID 집합, EARS 문장, 구성요소·NFR이 정본과 같고,
    필수 셀 공란이 0이며, 모든 AC에 테스트 ID가 있고, 드롭다운 2종·머리글 고정·필터가 걸려 있으면 PASS(종료 코드 0).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]      # .../실습산출물/1주차
FOLDER = ROOT.parents[1]                        # .../jang_retail-chatbot
REPO = ROOT.parents[2]                          # 저장소 루트
SDD = REPO / "산출물" / "sdd"
SPEC = SDD / "01_planning/01_feature/fmc_feature_spec.md"
NFR_MD = SDD / "01_planning/08_nonfunctional/fmc_nonfunctional.md"
ARCH = SDD / "01_planning/03_architecture/fmc_architecture.md"
TRACE = SDD / "04_verify/fmc_traceability_matrix.md"
VIEW = ROOT / "P2_분석/W1-P2-01_요구사항정본.md"
README = FOLDER / "README.md"
P5_DOC = ROOT / "P5_테스트/W1-P5-01_테스트시나리오.md"
OUT = ROOT / "P2_분석/W1-P2-02_요구사항명세서.xlsx"

SHEETS = ["표지", "개요", "기능요구", "비기능요구", "추적표", "변경이력"]
FR_HEAD = ["ID", "구분", "요구명", "EARS 수용기준", "우선순위", "관련 시나리오", "담당 서비스(FC-nn)", "검증 방법", "상태"]
NFR_HEAD = ["ID", "품질 속성", "항목", "목표 수치", "측정 방법", "가정 여부", "관련 AC"]
TR_HEAD = ["AC ID", "FR", "관련 시나리오", "데모 시나리오", "구성요소(FC)", "시퀀스", "NFR", "ADR", "테스트 ID(층)"]
PRIORITIES = ["Must", "Should", "Could", "Won't"]
STATUSES = ["초안", "확정", "구현", "검증"]
CHANGELOG = [
    ("0.1", "2026-11-27", "W1-P2-02", "명세서 Excel 최초 생성(FR 9·AC 30·NFR 8), 정본 markdown 직접 파싱"),
    ("0.2", "2026-11-27", "W1-P5-01", "우선순위(제안)와 AC별 테스트 ID(층) 열 채움, 재생성"),
]
AC_RE = re.compile(r"FMC-F\d{3}-AC\d+")
TS_RE = re.compile(r"(TS-[A-Z0-9]+-\d+)\((단위|통합|E2E)\)")

# ---------------------------------------------------------------- 정본 파싱


def table_rows(block: str) -> list[list[str]]:
    """마크다운 표의 데이터 행(머리글·구분선 제외)."""
    lines = [ln for ln in block.splitlines() if ln.startswith("|")]
    out = []
    for i, ln in enumerate(lines):
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if i == 0 or set("".join(cells)) <= set("-: "):
            continue
        out.append(cells)
    return out


def section(text: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        raise SystemExit(f"절을 찾지 못함: {heading}")
    return m.group(1)


def parse_all() -> dict:
    spec = SPEC.read_text(encoding="utf-8")
    # FR: '### F001 이름' 아래 AC 표
    fr: dict[str, dict] = {}
    for m in re.finditer(r"^### (F\d{3}) (.+?)$(.*?)(?=^### |^## |\Z)", section(spec, "2. 수용기준"), re.M | re.S):
        fid = f"FMC-{m.group(1)}"
        acs = []
        for r in table_rows(m.group(3)):
            acs.append({"id": r[0], "side": r[1], "kind": r[2], "pattern": r[3], "text": r[4], "basis": r[5]})
        fr[fid] = {"name": m.group(2).strip(), "acs": acs}
    # 구분: §1 그룹 표
    group = {}
    for r in table_rows(section(spec, "1. 기능 분해")):
        for f in re.findall(r"F\d{3}", r[1]):
            group[f"FMC-{f}"] = r[0]
    # 데모 시나리오 §3
    demo = {}
    for r in table_rows(section(spec, "3. 데모 시나리오")):
        for a in AC_RE.findall(r[2]):
            demo.setdefault(a, []).append(f"데모 {r[0]}")
    # NFR
    nfr = [r for r in table_rows(NFR_MD.read_text(encoding="utf-8")) if r[0].startswith("FMC-NFR-")]
    # 구성요소 이름(FC-nn)
    fc_name = {}
    for ln in ARCH.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| (FC-\d\d) \| (.+?) \|", ln)
        if m and m.group(1) not in fc_name:
            fc_name[m.group(1)] = m.group(2)
    # 추적성 매트릭스
    trace = {}
    for r in table_rows(TRACE.read_text(encoding="utf-8")):
        if r[0].startswith("FMC-F") and len(r) >= 10:
            trace[r[0]] = {"fc": [x.strip() for x in r[1].split(",") if x.strip() != "—"],
                           "seq": r[3], "nfr": r[6], "adr": r[9]}
    # 이 폴더의 보기 문서: 우선순위·시나리오·AC 개수(§2), 테스트 ID(§6)
    view = VIEW.read_text(encoding="utf-8")
    meta = {}
    for r in table_rows(section(view, "2. 요구 색인 (기능 요구").split("### 비기능")[0]):
        if r[0].startswith("FMC-F"):
            meta[r[0]] = {"scenario": r[2], "ac_count": int(r[3]), "priority": r[4]}
    tests = {}
    for r in table_rows(section(view, "6. AC별 테스트 ID")):
        if r[0].startswith("FMC-F"):
            tests[r[0]] = r[1]
    # 개요: README §2
    ov = {r[0]: r[1] for r in table_rows(section(README.read_text(encoding="utf-8"), "2. 공통 기준 사실"))}
    return {"fr": fr, "group": group, "demo": demo, "nfr": nfr, "fc_name": fc_name,
            "trace": trace, "meta": meta, "tests": tests, "ov": ov}


def fr_services(d: dict, fid: str) -> str:
    fcs: list[str] = []
    for a in d["fr"][fid]["acs"]:
        for fc in d["trace"][a["id"]]["fc"]:
            if fc not in fcs:
                fcs.append(fc)
    return "\n".join(f"{fc} {d['fc_name'][fc]}" for fc in sorted(fcs))


def fr_verify_method(d: dict, fid: str) -> str:
    layers: list[str] = []
    for a in d["fr"][fid]["acs"]:
        for _, layer in TS_RE.findall(d["tests"][a["id"]]):
            if layer not in layers:
                layers.append(layer)
    order = ["단위", "통합", "E2E"]
    return " · ".join(sorted(layers, key=order.index))


def ac_line(a: dict) -> str:
    return f"{a['id']} [{a['side']}/{a['kind']}/{a['pattern']}] {a['text']}"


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


# ---------------------------------------------------------------- 생성


def generate() -> None:
    d = parse_all()
    wb = Workbook()

    ws = wb.active
    ws.title = "표지"
    ws["A1"] = "요구사항 명세서 — FMC (FDC 수집 모니터링 코파일럿)"
    ws["A1"].font = Font(bold=True, size=18)
    cover = [("문서명", "요구사항 명세서"), ("문서 ID", "W1-P2-02"), ("버전", CHANGELOG[-1][0]),
             ("작성일", CHANGELOG[-1][1]), ("작성자", "장우정 (Claude Code 생성 보조)"),
             ("정본", "산출물/sdd/01_planning/01_feature/fmc_feature_spec.md, 08_nonfunctional/fmc_nonfunctional.md"),
             ("보기 문서", "jang_retail-chatbot/실습산출물/1주차/P2_분석/W1-P2-01_요구사항정본.md (우선순위·테스트 ID)"),
             ("주의", "이 파일은 정본에서 생성한 파생물입니다. 수정은 정본에서 하고 다시 생성하세요. 모든 데이터는 시뮬레이션입니다.")]
    write_table(ws, 3, ["항목", "내용"], [list(x) for x in cover], [16, 100])

    ws = wb.create_sheet("개요")
    ov = d["ov"]
    rows = [[k, ov[k]] for k in ("제목", "도메인 코드", "사용자 질문 4가지", "잴 기준", "판정 원칙", "쓰기 차단", "하지 않는 것")]
    rows += [[fid, f"{v['name']} (AC {len(v['acs'])}개)"] for fid, v in d["fr"].items()]
    last = write_table(ws, 1, ["구분", "내용"], rows, [22, 110])
    finish_list_sheet(ws, 1, last, 2)

    ws = wb.create_sheet("기능요구")
    fr_rows = []
    for fid, v in d["fr"].items():
        m = d["meta"][fid]
        fr_rows.append([fid, d["group"][fid], v["name"], "\n".join(ac_line(a) for a in v["acs"]),
                        m["priority"], m["scenario"], fr_services(d, fid), fr_verify_method(d, fid), "초안"])
    last = write_table(ws, 1, FR_HEAD, fr_rows, [11, 18, 22, 90, 10, 20, 34, 16, 8])
    finish_list_sheet(ws, 1, last, len(FR_HEAD))
    dv_pri = DataValidation(type="list", formula1='"' + ",".join(PRIORITIES) + '"', allow_blank=False)
    dv_pri.add(f"E2:E{last}")
    dv_st = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=False)
    dv_st.add(f"I2:I{last}")
    ws.add_data_validation(dv_pri)
    ws.add_data_validation(dv_st)

    ws = wb.create_sheet("비기능요구")
    last = write_table(ws, 1, NFR_HEAD, [list(r[:7]) for r in d["nfr"]], [12, 14, 22, 40, 34, 36, 28])
    finish_list_sheet(ws, 1, last, len(NFR_HEAD))

    ws = wb.create_sheet("추적표")
    tr_rows = []
    for fid, v in d["fr"].items():
        for a in v["acs"]:
            t = d["trace"][a["id"]]
            tr_rows.append([a["id"], fid, d["meta"][fid]["scenario"], ", ".join(d["demo"].get(a["id"], [])) or "—",
                            ", ".join(t["fc"]), t["seq"], t["nfr"], t["adr"], d["tests"][a["id"]]])
    last = write_table(ws, 1, TR_HEAD, tr_rows, [16, 11, 20, 14, 24, 10, 14, 18, 44])
    finish_list_sheet(ws, 1, last, len(TR_HEAD))

    ws = wb.create_sheet("변경이력")
    last = write_table(ws, 1, ["버전", "일자", "프롬프트", "내용"], [list(x) for x in CHANGELOG], [8, 12, 12, 80])
    finish_list_sheet(ws, 1, last, 4)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    n_ac = sum(len(v["acs"]) for v in d["fr"].values())
    print(f"생성: {OUT.relative_to(ROOT)}  (FR {len(d['fr'])} · NFR {len(d['nfr'])} · AC {n_ac})")


# ---------------------------------------------------------------- 역검증


def rows_of(ws, min_row: int = 2) -> list[list]:
    return [[c.value for c in row] for row in ws.iter_rows(min_row=min_row) if row[0].value]


def verify(xlsx: Path) -> int:
    d = parse_all()
    wb = load_workbook(xlsx)
    res: list[tuple[str, str, bool, str]] = []

    res.append(("시트 6개·이름", "표지·개요·기능요구·비기능요구·추적표·변경이력", wb.sheetnames == SHEETS, ", ".join(wb.sheetnames)))

    ws = wb["기능요구"]
    head = [c.value for c in ws[1]]
    data = rows_of(ws)
    res.append(("기능요구 머리글", "9열 규격", head == FR_HEAD, f"{len(head)}열"))
    ids_md = list(d["fr"])
    res.append(("FR 개수·ID", f"정본 {len(ids_md)}", [r[0] for r in data] == ids_md, f"Excel {len(data)}"))
    ac_md = [a["id"] for v in d["fr"].values() for a in v["acs"]]
    ac_x = [a for r in data for a in AC_RE.findall("\n".join(ln.split(" ")[0] for ln in (r[3] or "").split("\n")))]
    res.append(("AC 개수·ID", f"정본 {len(ac_md)}", ac_x == ac_md, f"Excel {len(ac_x)}"))
    res.append(("보기 문서 AC 개수 = 정본", "FR마다 일치", all(d["meta"][f]["ac_count"] == len(d["fr"][f]["acs"]) for f in ids_md), "W1-P2-01 §2"))
    diff = [r[0] for r in data if r[3] != "\n".join(ac_line(a) for a in d["fr"][r[0]]["acs"])] if [r[0] for r in data] == ids_md else ["ID 불일치"]
    res.append(("EARS 문장 = 정본", "불일치 0", not diff, str(diff or 0)))
    svc_diff = [r[0] for r in data if r[0] in d["fr"] and r[6] != fr_services(d, r[0])]
    res.append(("담당 서비스(FC) = 매트릭스", "불일치 0", not svc_diff, str(svc_diff or 0)))
    pri_bad = [r[0] for r in data if r[4] not in PRIORITIES]
    st_bad = [r[0] for r in data if r[8] not in STATUSES]
    res.append(("우선순위·상태 값", "드롭다운 값만", not pri_bad and not st_bad, str(pri_bad + st_bad or 0)))

    ws2 = wb["비기능요구"]
    nfr_x = rows_of(ws2)
    nfr_ok = [r[0] for r in nfr_x] == [r[0] for r in d["nfr"]] and all(list(r[:7]) == x for r, x in zip(nfr_x, [r[:7] for r in d["nfr"]]))
    res.append(("NFR 개수·ID·내용", f"정본 {len(d['nfr'])}", nfr_ok, f"Excel {len(nfr_x)}"))

    wt = wb["추적표"]
    tr_x = rows_of(wt)
    res.append(("추적표 AC 행", f"정본 {len(ac_md)}", [r[0] for r in tr_x] == ac_md, f"Excel {len(tr_x)}"))
    fc_bad = [r[0] for r in tr_x if r[0] in d["trace"] and r[4] != ", ".join(d["trace"][r[0]]["fc"])]
    res.append(("추적표 FC = 매트릭스", "불일치 0", not fc_bad, str(fc_bad or 0)))
    tid_bad = [r[0] for r in tr_x if not TS_RE.search(r[8] or "") or r[8] != d["tests"].get(r[0])]
    res.append(("AC별 테스트 ID", "공란·불일치 0", not tid_bad, str(tid_bad or 0)))

    blanks = [f"기능요구 {r[0]}:{FR_HEAD[i]}" for r in data for i, v in enumerate(r) if v in (None, "")]
    blanks += [f"비기능요구 {r[0]}:{NFR_HEAD[i]}" for r in nfr_x for i, v in enumerate(r[:7]) if v in (None, "")]
    blanks += [f"추적표 {r[0]}:{TR_HEAD[i]}" for r in tr_x for i, v in enumerate(r) if v in (None, "")]
    res.append(("필수 셀 공란", "0", not blanks, str(blanks[:5] or 0)))

    dvs = [(dv.formula1, str(dv.sqref)) for dv in ws.data_validations.dataValidation]
    has_pri = any("Must" in f and s.startswith("E") for f, s in dvs)
    has_st = any("초안" in f and s.startswith("I") for f, s in dvs)
    res.append(("드롭다운(우선순위·상태)", "2종", has_pri and has_st, str(dvs)))
    fz = all(wb[n].freeze_panes == "A2" and bool(wb[n].auto_filter.ref) for n in ("기능요구", "비기능요구", "추적표"))
    res.append(("머리글 고정·필터", "기능요구·비기능요구·추적표", fz, f"{ws.freeze_panes} / {ws.auto_filter.ref}"))

    if P5_DOC.exists():  # W1-P5-01 이후: 보기 문서의 테스트 ID가 시나리오 문서에 있는지
        p5 = P5_DOC.read_text(encoding="utf-8")
        used = {t for v in d["tests"].values() for t, _ in TS_RE.findall(v)}
        missing = sorted(t for t in used if f"| {t} |" not in p5)
        res.append(("테스트 ID ∈ 시나리오 문서", "누락 0", not missing, str(missing or 0)))

    print("| 검증 항목 | 기준 | 결과 | 값 |\n|---|---|---|---|")
    for n, rule, ok, v in res:
        print(f"| {n} | {rule} | {'PASS' if ok else 'FAIL'} | {v} |")
    print("\n| 시트 | 행 수(머리글 포함) | 열 수 |\n|---|---|---|")
    for name in wb.sheetnames:
        s = wb[name]
        print(f"| {name} | {s.max_row} | {s.max_column} |")
    ok_all = all(r[2] for r in res)
    print(f"\n종합: {'PASS' if ok_all else 'FAIL'}")
    return 0 if ok_all else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="요구사항 명세서 Excel 생성/검증")
    ap.add_argument("--verify", action="store_true", help="생성 후 다시 읽어 정본과 대조")
    ap.add_argument("--verify-only", action="store_true", help="생성하지 않고 Excel만 대조(손 수정 감지)")
    ap.add_argument("--xlsx", type=Path, default=OUT, help="--verify-only에서 대조할 파일(음성 시험용)")
    args = ap.parse_args()
    if args.verify_only:
        return verify(args.xlsx)
    generate()
    return verify(OUT) if args.verify else 0


if __name__ == "__main__":
    sys.exit(main())
