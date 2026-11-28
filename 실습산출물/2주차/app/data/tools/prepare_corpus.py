"""문서 코퍼스 준비 — 후보 CSV → 문서 Bronze 레코드 + 쪽 표시 추출 텍스트 (W2-P2-02 요청 2).

입력  산출물/최종/FMC/FMC_자료_적재후보.csv (230건 판정, 점검 문서 §5 의 Bronze 필드 제안)
      원문 PDF 폴더 — 저장소 밖(저작권·1.58 GB). 환경 변수 FMC_PDF_ROOT 또는 --pdf-root
출력  app/data/raw/docs/bronze_docs.jsonl          서지·해시·이용 조건 레코드(저장소에 커밋)
      app/data/raw/docs/prepare_report.json        건수·검사 결과
      app/data/local/text/<doc_id>.txt              쪽 표시 포함 추출 텍스트(저장소 제외 — 로컬 RAG 전용, .gitignore)
      app/data/raw/docs/test_defects/*.jsonl         의도적 결함 문서(이용 조건·열람일 누락) — 시험 전용

규칙
- 회사 이름은 어떤 출력에도 넣지 않는다: 후보 CSV 의 폴더(category)는 `NN_주제`만 남기고 업체 이름이 든 폴더는 중립 이름으로 바꾼다.
- 이용 조건: `redistribution` 은 두 값만 — `가능`(CC 계열 표기) / `로컬만`. 후보 CSV 의 긴 문구를 바꿔 쓴다.
- 출처 URL·열람일(F005-AC3): Q-4 권장값 — 열람일 = 점검 실행일 2026-11-21. URL 은 등록번호 접두로 형식을 정하되
  검증하지 못한 형식은 `source_url_status` 에 '형식 확인 필요'로 남긴다(문서 안 속임 없음).
- 쪽 번호가 있는 텍스트: `### p.N` 줄로 쪽을 나눈다(청킹 때 page 메타데이터로 쓴다).
- 같은 입력 → 같은 출력(시각은 매개변수 --as-of).

실행(2주차 폴더에서)
  uv run --with pypdf python3.12 -I app/data/tools/prepare_corpus.py --tier core
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
REPO = APP.parents[3]  # .../심화 프로젝트
CSV_DEFAULT = REPO / "산출물/최종/FMC/FMC_자료_적재후보.csv"
ACCESSED_ON = "2026-11-21"  # Q-4 권장값: 점검 실행일

NEUTRAL_CATEGORY = {"01_KCTECH_케이씨텍": "01_소재_공정업체_자료"}
URL_PATTERNS = {
    # 확인 근거: KISTI 저장소 기록이 가리키는 보고서 상세 주소 형식(2018년 기록). 현재 형식은 확인 필요.
    "TRKO": ("http://www.ndsl.kr/ndsl/search/detail/report/reportSearchResultDetail.do?cn={id}", "형식 확인 필요(KISTI 저장소 기록 기준)"),
}
ID_IN_TITLE = re.compile(r"((?:TRKO|NART|NPAP|DIKO|JAKO|ATN)[A-Z0-9]*\d{6,})")


def redistribution_of(raw: str) -> str:
    return "가능" if raw.startswith("가능") else "로컬만"


def doc_id_of(row: dict) -> str:
    raw = row["id"].strip()
    if raw and raw != "-":
        return raw
    m = ID_IN_TITLE.search(row["title"]) or ID_IN_TITLE.search(row["path"])  # Q-5 권장: 제목·파일명 끝 번호
    return m.group(1) if m else "DOC-" + hashlib.sha256(row["path"].encode()).hexdigest()[:12]


def source_url(doc_id: str) -> tuple[str | None, str]:
    for prefix, (pat, status) in URL_PATTERNS.items():
        if doc_id.startswith(prefix):
            return pat.format(id=doc_id), status
    # TRKO(국가R&D보고서) 외 접두(JAKO·NART·DIKO·NPAP 등)는 NDSL 상세 URL 형식을 확인하지 못해
    # 빈 값으로 둔다(추측 URL을 적지 않는다 — R-4). 팀·교수님 확인 필요(W2-P1-02 Q-4 후속).
    return None, "URL 형식 미확인(TRKO 외 접두) — 추측 링크를 넣지 않음, 확인 필요"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pages(pdf: Path) -> list[str]:
    from pypdf import PdfReader  # uv run --with pypdf

    rd = PdfReader(str(pdf))
    if rd.is_encrypted:
        rd.decrypt("")  # 열람 암호 없는 '쓰기 제한' PDF — 빈 암호로 열린다(점검 문서 §1)
    return [(pg.extract_text() or "").strip() for pg in rd.pages]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=CSV_DEFAULT)
    ap.add_argument("--pdf-root", type=Path, default=Path(os.environ.get("FMC_PDF_ROOT", "")) if os.environ.get("FMC_PDF_ROOT") else None)
    ap.add_argument("--tier", choices=["core", "all"], default="core", help="core=핵심 63건(Must), all=결정이 '적재'인 150건")
    ap.add_argument("--out", type=Path, default=APP / "data/raw/docs")
    ap.add_argument("--text-out", type=Path, default=APP / "data/local/text")
    ap.add_argument("--as-of", default="2026-11-28", help="생성 시각 표기(시계를 읽지 않는다 — 재현성)")
    ap.add_argument("--no-text", action="store_true", help="PDF 를 열지 않고 서지만 만든다")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(a.csv, encoding="utf-8-sig")))
    want = [r for r in rows if r["decision"] == "적재" and (a.tier == "all" or r["fmc_tier"] == "핵심")]
    a.out.mkdir(parents=True, exist_ok=True)
    a.text_out.mkdir(parents=True, exist_ok=True)
    pdf_root = a.pdf_root
    if not a.no_text and (pdf_root is None or not pdf_root.exists()):
        print("PDF 폴더를 찾을 수 없다 — --pdf-root 또는 FMC_PDF_ROOT 를 지정(저장소 밖)", file=sys.stderr)
        return 2

    recs, problems = [], []
    seen = set()
    for r in want:
        did = doc_id_of(r)
        if did in seen:
            problems.append({"doc_id": did, "problem": "doc_id 중복"})
            continue
        seen.add(did)
        url, url_status = source_url(did)
        rec = {
            "doc_id": did,
            "title": r["title"],
            "source_type": r["source_type"],
            "year": int(r["year"]) if r["year"].isdigit() else None,
            "pages": int(r["pages"]),
            "category_code": NEUTRAL_CATEGORY.get(r["category"], r["category"]),
            "license_mark": r["license_mark"],
            "redistribution": redistribution_of(r["redistribution"]),
            "fmc_tier": r["fmc_tier"],
            "sha256": r["sha256"],
            "source_url": url,
            "source_url_status": url_status,
            "accessed_on": ACCESSED_ON,
            "origin": "local_pdf(저장소 밖)",
            "is_simulated": False,
            "text_path": None,
            "extract": {"status": "건너뜀" if a.no_text else None, "chars": None, "pages_with_text": None},
        }
        if not a.no_text:
            pdf = pdf_root / r["path"]
            if not pdf.exists():
                problems.append({"doc_id": did, "problem": "PDF 없음"})
                rec["extract"]["status"] = "PDF 없음"
            else:
                got = sha256_file(pdf)
                if got != r["sha256"]:
                    problems.append({"doc_id": did, "problem": "sha256 불일치", "csv": r["sha256"][:12], "file": got[:12]})
                try:
                    pages = extract_pages(pdf)
                except Exception as e:  # noqa: BLE001
                    problems.append({"doc_id": did, "problem": f"추출 실패 {type(e).__name__}"})
                    rec["extract"]["status"] = "추출 실패"
                    pages = []
                if pages:
                    body = "\n\n".join(f"### p.{i}\n{t}" for i, t in enumerate(pages, 1))
                    tp = a.text_out / f"{did}.txt"
                    tp.write_text(body, encoding="utf-8")
                    try:
                        rec["text_path"] = str(tp.relative_to(APP))
                    except ValueError:
                        rec["text_path"] = str(tp)  # --text-out 이 app/ 밖(시험용 등)일 때
                    rec["extract"] = {"status": "완료", "chars": len(body), "pages_with_text": sum(1 for t in pages if len(t) >= 20),
                                      "pages_extracted": len(pages)}
        recs.append(rec)

    with open(a.out / "bronze_docs.jsonl", "w", encoding="utf-8") as f:
        for rec in recs:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")

    # 의도적 결함(시험 전용, 가상 표시): 이용 조건 누락 1 · 열람일 누락 1 — 파이프라인 품질 게이트가 막아야 한다
    td = a.out / "test_defects"
    td.mkdir(exist_ok=True)
    defects = [
        {"doc_id": "TEST-NO-LICENSE", "title": "[시험 전용·가상] 이용 조건 없는 문서", "source_type": "시험", "pages": 1, "license_mark": None,
         "redistribution": None, "fmc_tier": "핵심", "sha256": hashlib.sha256(b"TEST-NO-LICENSE").hexdigest(), "source_url": "https://example.invalid/a",
         "accessed_on": ACCESSED_ON, "is_simulated": True, "defect": "license_mark·redistribution 결측(F005-AC3 위반)"},
        {"doc_id": "TEST-NO-ACCESSED", "title": "[시험 전용·가상] 열람일 없는 문서", "source_type": "시험", "pages": 1, "license_mark": "표기 없음",
         "redistribution": "로컬만", "fmc_tier": "핵심", "sha256": hashlib.sha256(b"TEST-NO-ACCESSED").hexdigest(), "source_url": "https://example.invalid/b",
         "accessed_on": None, "is_simulated": True, "defect": "accessed_on 결측(F005-AC3 위반)"},
    ]
    with open(td / "bronze_docs_defects.jsonl", "w", encoding="utf-8") as f:
        for d in defects:
            f.write(json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n")

    ok = [r for r in recs if r["extract"]["status"] == "완료"]
    try:
        csv_disp = str(a.csv.resolve().relative_to(REPO))
    except ValueError:
        csv_disp = str(a.csv)
    report = {
        "as_of": a.as_of, "tier": a.tier, "csv": csv_disp, "후보 행": len(rows), "대상": len(want), "레코드": len(recs),
        "추출 완료": len(ok), "추출 쪽 합계": sum(r["extract"]["pages_extracted"] for r in ok), "글자 합계": sum(r["extract"]["chars"] for r in ok),
        "redistribution": {"가능": sum(r["redistribution"] == "가능" for r in recs), "로컬만": sum(r["redistribution"] == "로컬만" for r in recs)},
        "source_url_status": {s: sum(r["source_url_status"] == s for r in recs) for s in sorted({r["source_url_status"] for r in recs})},
        "문제": problems, "결함 시험 문서": len(defects),
    }
    (a.out / "prepare_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 1 if any(p["problem"] != "추출 실패" and p["problem"] != "PDF 없음" for p in problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())
