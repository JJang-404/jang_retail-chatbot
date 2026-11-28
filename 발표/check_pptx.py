"""FMC_발표.pptx 역검증 — 파일을 다시 열어 검사하고 표로 출력한다. 종료 코드 0=PASS / 1=FAIL.

실행 (jang_retail-chatbot/발표 에서)
    uv run --no-project --python 3.12 --with python-pptx==1.0.2 --with beautifulsoup4==4.12.3 check_pptx.py

검사: 11장 · 장마다 제목(=HTML h1) · 빈 슬라이드 없음 · 글자 크기(본문 ≥HTML 18px=13.5pt, 제목 ≥24pt) ·
      글꼴 명시(Freesentation face / 고정폭) · 글상자 넘침 · 도형이 슬라이드 안 ·
      **가림 검사**(글자 있는 도형이 자기보다 위에 오는 불투명 도형·사진에 덮이지 않는가 — 표지 제목이 사진 뒤로 간 결함을 잡는다) ·
      **z-순서**(표지 제목이 사진·띠보다 뒤에 있지 않은가) ·
      자리·크기가 HTML 측정값(layout.json)과 같은가 · transition/timing · 클릭 수 = HTML 단계 수 ·
      쪽 번호 1~10장만 'n / 10'·마지막 장 없음·위치 같음·애니메이션 아님 · 다이어그램 PNG 4장 임베드·종횡비 유지
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup
from pptx import Presentation
from pptx.util import Emu

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_pptx as B  # noqa: E402

HERE = Path(__file__).resolve().parent
PPTX = HERE / "FMC_발표.pptx"
NS = {"a": B.NS_A, "p": B.NS_P}

soup = BeautifulSoup(B.HTML.read_text(encoding="utf8"), "html.parser")
secs = soup.select("#stage > section.slide")
prs = Presentation(str(PPTX))
slides = list(prs.slides)
SWE, SHE = prs.slide_width, prs.slide_height

results: list[tuple[str, str, str]] = []
fails: list[str] = []


def rec(name: str, ok: bool, detail: str = ""):
    results.append((name, "PASS" if ok else "FAIL", detail))
    if not ok:
        fails.append(f"{name} — {detail}")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\v", " ").replace("\n", " ")).strip()


def rect(sh):
    return (sh.left, sh.top, sh.left + sh.width, sh.top + sh.height)


def inter(a, b) -> float:
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h


rec("슬라이드 수 11, 16:9", len(slides) == 11 and abs(SWE / SHE - 16 / 9) < 0.01, f"{len(slides)}장")

# ── 제목 ─────────────────────────────────────────────────────────
no_title, mismatch = [], []
for i, (s, sec) in enumerate(zip(slides, secs), 1):
    t = s.shapes.title
    got = norm(t.text_frame.text) if t is not None else ""
    want = norm(sec.find("h1").get_text(" "))
    if not got:
        no_title.append(i)
    if got != want or norm(sec["data-title"]) != got:
        mismatch.append((i, got, want))
rec("모든 슬라이드에 제목", not no_title, f"없음: {no_title}")
rec("제목 = HTML h1 · data-title", not mismatch, f"{len(mismatch)}건 {mismatch[:2]}")

# ── 빈 슬라이드·안내문 ───────────────────────────────────────────
empty = [i for i, s in enumerate(slides, 1)
         if len([sh for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]) < 2]
rec("빈 슬라이드 없음(글 있는 도형 2개 이상)", not empty, f"{empty}")
bad_words = [(i, sh.text_frame.text[:20]) for i, s in enumerate(slides, 1) for sh in s.shapes
             if sh.has_text_frame and re.search(r"lorem|todo|click to|텍스트를 입력|제목을 입력", sh.text_frame.text, re.I)]
rec("Lorem/TODO/기본 안내문 없음", not bad_words, f"{bad_words}")

# ── 글자 크기·글꼴·넘침·경계 ─────────────────────────────────────
small, nofont, overflow, outside = [], [], [], []
OK_FONTS = set(B.FACES) | {B.MONO}
for i, s in enumerate(slides, 1):
    for sh in s.shapes:
        if sh.left is not None and (sh.left < -10 or sh.top < -10 or sh.left + sh.width > SWE + 10
                                    or sh.top + sh.height > SHE + 10):
            outside.append((i, sh.name, Emu(sh.left).inches, Emu(sh.width).inches))
        if not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        is_title = sh == s.shapes.title
        fine = sh.name in (B.PAGE_NAME, B.FINE_NAME)  # 쪽 번호·표지 잔글씨는 템플릿 크기 그대로
        tf = sh.text_frame
        paras = []
        for p in tf.paragraphs:
            size, nbold, nrun = None, 0, 0
            text = "".join("\n" if ch.tag == f"{{{B.NS_A}}}br" else (ch.findtext(f"{{{B.NS_A}}}t") or "")
                           for ch in p._p if ch.tag in (f"{{{B.NS_A}}}r", f"{{{B.NS_A}}}br"))
            for r in p.runs:
                sz = r.font.size.pt if r.font.size else None
                if sz is None:
                    small.append((i, sh.name, "크기 없음"))
                    continue
                size = sz if size is None else min(size, sz)
                nrun += 1
                nbold += r.font.name in (B.F_BOLD, B.F_XB, B.F_BLACK)
                if not fine and sz < (24 if is_title else B.MIN_PT):
                    small.append((i, r.text[:12], sz))
                rPr = r._r.rPr
                ea = rPr.find(f"{{{B.NS_A}}}ea") if rPr is not None else None
                lat = rPr.find(f"{{{B.NS_A}}}latin") if rPr is not None else None
                if lat is None or ea is None or r.font.name not in OK_FONTS:
                    nofont.append((i, r.text[:12], r.font.name))
            if size:
                lh = (p.line_spacing.pt / size) if p.line_spacing is not None else B.LH
                # 굵기가 섞인 문단은 보통 폭으로 잰다(전부 굵게 재면 줄 수가 과하게 나온다)
                paras.append(dict(text=text, size=size, bold=nrun > 0 and nbold == nrun, lh=lh))
        if paras:
            need = B.paras_h(paras, Emu(sh.width).inches, Emu(tf.margin_left).inches, Emu(tf.margin_top).inches)
            have = Emu(sh.height).inches
            if need > have + 0.10:
                overflow.append((i, tf.text[:16], round(need, 2), round(have, 2)))
rec(f"글자 크기: 본문 ≥{B.MIN_PT}pt(HTML 18px)·제목 ≥24pt", not small, f"{small[:3]}")
rec("모든 run 에 글꼴(latin·ea) 명시 · Freesentation face", not nofont, f"{nofont[:3]}")
rec("글상자 넘침 없음(글꼴 파일로 잰 높이 ≤ 상자 높이+0.1in)", not overflow, f"{overflow[:3]}")
rec("모든 도형이 슬라이드 안", not outside, f"{outside[:3]}")

# ── 가림(occlusion)·z-순서 ───────────────────────────────────────
def opaque(sh) -> bool:
    """뒤 글자를 완전히 덮는 도형인가 — 알파 없는 단색 채움, 또는 투명도 없는 사진(JPEG)"""
    if sh.shape_type == 13:  # PICTURE
        try:
            return sh.image.content_type in ("image/jpeg", "image/jpg")
        except Exception:
            return False
    if not sh.has_text_frame and sh.shape_type is None:
        return False
    try:
        sf = sh.fill._xPr.find(f"{{{B.NS_A}}}solidFill")
    except Exception:
        return False
    if sf is None:
        return False
    clr = sf.find(f"{{{B.NS_A}}}srgbClr")
    return clr is not None and clr.find(f"{{{B.NS_A}}}alpha") is None


def border_only(sh) -> bool:
    """채움 없이 테두리만 있는 도형(.tbd 점선 상자 같은 것)"""
    if sh.shape_type == 13 or sh.left is None:
        return False
    try:
        xpr = sh.fill._xPr
        ln = sh.line._get_or_add_ln()
    except Exception:
        return False
    if xpr.find(f"{{{B.NS_A}}}noFill") is None:
        return False
    return ln.find(f"{{{B.NS_A}}}solidFill") is not None


hidden, zbad, crossed = [], [], []
for i, s in enumerate(slides, 1):
    shapes = list(s.shapes)
    for k, sh in enumerate(shapes):
        if not sh.has_text_frame or not sh.text_frame.text.strip() or sh.left is None:
            continue
        a = rect(sh)
        area = max(1, sh.width * sh.height)
        for later in shapes[k + 1:]:
            if later.left is None or not opaque(later):
                continue
            if inter(a, rect(later)) / area >= 0.5:
                hidden.append((i, norm(sh.text_frame.text)[:16], later.name))
                break
    # 표지: 제목이 사진·띠보다 뒤에 있으면 안 된다
    if "cover-slide" in secs[i - 1].get("class", []):
        order = {id(x._element): j for j, x in enumerate(shapes)}
        ti = order[id(s.shapes.title._element)]
        bg = [j for j, x in enumerate(shapes) if opaque(x) and x != s.shapes.title]
        if bg and ti < max(bg):
            zbad.append((i, ti, max(bg)))
    # 테두리만 있는 도형(.tbd 점선)이 남의 글자를 가로지르면 안 된다 — 자기 글상자는 통째로 감싸야 한다
    for t in shapes:
        if not border_only(t):
            continue
        a = rect(t)
        for sh in shapes:
            if sh is t or not sh.has_text_frame or not sh.text_frame.text.strip() or sh.left is None:
                continue
            b = rect(sh)
            if inter(a, b) <= 0:
                continue
            inside = a[0] <= b[0] + 9525 and a[1] <= b[1] + 9525 and a[2] >= b[2] - 9525 and a[3] >= b[3] - 9525
            if not inside:
                crossed.append((i, t.name, norm(sh.text_frame.text)[:18]))
rec("가림 없음(글자가 뒤에 오는 불투명 도형·사진에 덮이지 않음)", not hidden, f"{hidden[:3]}")
rec("테두리 도형이 남의 글자를 가로지르지 않음(.tbd 점선)", not crossed, f"{len(crossed)}건 {crossed[:4]}")
rec("표지 제목이 사진·띠보다 앞", not zbad, f"{zbad}")

# ── 자리·크기가 HTML 측정값과 같은가 ─────────────────────────────
import json  # noqa: E402

measured = json.loads((HERE / "layout.json").read_text(encoding="utf8"))
pos_bad = []
for i, (s, sec, m) in enumerate(zip(slides, secs, measured), 1):
    h1 = sec.find("h1")
    # h1 의 측정 경로를 찾아 제목 자리와 맞춰 본다
    path, cur = None, sec
    stack = [([], sec)]
    while stack:
        p, el = stack.pop()
        for j, c in enumerate(B.kids(el)):
            q = p + [j]
            if c is h1:
                path = "/".join(map(str, q))
            stack.append((q, c))
    x, y, w, _h = m["boxes"][path]
    t = s.shapes.title
    if abs(Emu(t.left).inches - B.IN(x)) > 0.02 or abs(Emu(t.top).inches - B.IN(y)) > 0.02:
        pos_bad.append((i, round(Emu(t.left).inches, 2), round(B.IN(x), 2),
                        round(Emu(t.top).inches, 2), round(B.IN(y), 2)))
rec("제목 자리 = HTML 측정값(±0.02in)", not pos_bad, f"{pos_bad[:3]}")

# ── 전환·애니메이션 ──────────────────────────────────────────────
no_tr, no_tm, bad_tgt, click_mismatch, extra_tm = [], [], [], [], []
total_clicks = 0
for i, (s, sec) in enumerate(zip(slides, secs), 1):
    el = s._element
    if el.find("p:transition", NS) is None or el.find("p:transition/p:fade", NS) is None:
        no_tr.append(i)
    steps = {int(e["data-step"]) for e in sec.select("[data-step]") if not e.find_parent("svg") and e.name != "svg"}
    tm = el.find("p:timing", NS)
    if not steps:
        if tm is not None:
            extra_tm.append(i)
        continue
    if tm is None:
        no_tm.append(i)
        continue
    ids = {int(x.get("id")) for x in el.iter() if x.tag.endswith("}cNvPr")}
    tg = [int(x.get("spid")) for x in tm.iter(f"{{{B.NS_P}}}spTgt")]
    if not tg or any(t not in ids for t in tg):
        bad_tgt.append(i)
    clicks = len(tm.xpath(".//p:cTn[@nodeType='clickEffect']"))
    total_clicks += clicks
    if clicks != len(steps):
        click_mismatch.append((i, clicks, len(steps)))
rec("11장 모두 transition(fade)", not no_tr, f"없음: {no_tr}")
rec("단계 있는 장(7·8)만 timing", not no_tm and not extra_tm, f"없음 {no_tm} · 군더더기 {extra_tm}")
rec("timing 대상 도형 id 가 슬라이드에 존재", not bad_tgt, f"{bad_tgt}")
rec("클릭 효과 수 = HTML 단계 수", not click_mismatch, f"합계 {total_clicks}회 · 불일치 {click_mismatch[:3]}")

# ── 쪽 번호 ──────────────────────────────────────────────────────
pg_bad, pg_pos, pg_overlap, pg_anim, pg_font = [], set(), [], [], []
for i, (s, sec) in enumerate(zip(slides, secs), 1):
    pgs = [sh for sh in s.shapes if sh.name == B.PAGE_NAME]
    want = sec.select_one(".pno")
    if want is None:
        if pgs:
            pg_bad.append((i, "마지막 장에 쪽 번호가 있다"))
        continue
    if len(pgs) != 1 or norm(pgs[0].text_frame.text) != norm(want.get_text()):
        pg_bad.append((i, [norm(x.text_frame.text) for x in pgs], norm(want.get_text())))
        continue
    pg = pgs[0]
    pg_pos.add((round(pg.top / 20000), round((pg.left + pg.width) / 20000)))
    r = pg.text_frame.paragraphs[0].runs[0]
    if not (10 <= r.font.size.pt <= 12) or r.font.name not in OK_FONTS:
        pg_font.append((i, r.font.size.pt, r.font.name))
    for sh in s.shapes:
        if sh.shape_id != pg.shape_id and sh.left is not None and inter(rect(pg), rect(sh)) > 0:
            pg_overlap.append((i, sh.name))
    tm = s._element.find("p:timing", NS)
    if tm is not None and any(int(x.get("spid")) == pg.shape_id for x in tm.iter(f"{{{B.NS_P}}}spTgt")):
        pg_anim.append(i)
rec("쪽 번호 1~10장 'n / 10' 1개씩 · 11장은 없음", not pg_bad, f"{pg_bad[:3]}")
rec("쪽 번호 자리 모두 같음", len(pg_pos) == 1, f"{len(pg_pos)}종")
rec("쪽 번호 10~12pt · 글꼴 명시", not pg_font, f"{pg_font}")
rec("쪽 번호가 다른 도형과 겹치지 않음", not pg_overlap, f"{pg_overlap[:3]}")
rec("쪽 번호는 애니메이션 대상 아님", not pg_anim, f"{pg_anim}")

# ── 다이어그램·사진 ──────────────────────────────────────────────
want_dg = {"stopflow": 2, "arch-roles": 5, "aipath": 7, "azure": 9}
miss = []
for name, sn in want_dg.items():
    blob = (HERE / "pptx_assets" / f"diagram-{name}.png").read_bytes()
    ok = any(pic.image.blob == blob and pic.image.size[0] >= 1920
             for pic in slides[sn - 1].shapes if pic.shape_type == 13)
    if not ok:
        miss.append((name, sn))
rec("다이어그램 PNG 4장 임베드·참조(폭 ≥1920px)", not miss, f"{miss}")
distort = []
for i, s in enumerate(slides, 1):
    for sh in s.shapes:
        if sh.shape_type == 13 and not sh.crop_left and not sh.crop_right:
            w, h = sh.image.size
            if abs((sh.width / sh.height) / (w / h) - 1) > 0.02:
                distort.append((i, sh.name))
rec("그림 종횡비 유지(왜곡 없음 · 자른 표지 사진 제외)", not distort, f"{distort[:3]}")

# ── 문구가 HTML 과 같은가(장마다 주요 수치) ──────────────────────
miss_txt = []
for i, (s, sec) in enumerate(zip(slides, secs), 1):
    got = norm(" ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame))
    body = BeautifulSoup(str(sec), "html.parser")
    for sv in body.select("svg"):
        sv.decompose()
    for m in re.findall(r"\d[\d,.]*(?:%|초|개|건|매|장|밀리초|σ)?", norm(body.get_text(" ")))[:40]:
        if len(m) >= 3 and m not in got:
            miss_txt.append((i, m))
rec("HTML 의 수치가 모두 들어감", not miss_txt, f"{miss_txt[:5]}")

w = max(len(n) for n, _, _ in results)
for n, r, d in results:
    print(f"{r}  {n:<{w}}  {d}")
print(f"\n{len(results) - len(fails)}/{len(results)} PASS")
sys.exit(1 if fails else 0)
