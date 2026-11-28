"""FMC 발표 PPTX 생성기 — FMC_발표_핵심.html(11장)을 그대로 PPTX 로 옮긴다.

입력: 발표/FMC_발표_핵심.html   (문구·구조)
      발표/layout.json          (measure_layout.mjs 가 브라우저에서 잰 요소별 실제 박스, px)
      발표/pptx_assets/*.png|jpg(render_svgs.mjs 가 만든 다이어그램·로고 PNG + 캡처 JPG)
      발표/assets/template/cover-photo.jpg (표지 사진 — 매치업 공통 PPT 템플릿)
출력: 발표/FMC_발표.pptx — 16:9(13.333×7.5in), 전 장 전환(fade) + 7·8장만 단계별 등장(클릭마다 fade)

자리·크기: HTML 덱은 1280×720px 판이고 PPT 는 13.333×7.5in 이라 **1px = 1/96in · 1px = 0.75pt** 로 1:1 대응한다.
      그래서 글자 크기뿐 아니라 **모든 상자의 좌표·크기를 브라우저가 실제로 잰 값(layout.json)에서 가져온다.**
      파이썬 쪽에서 높이를 추정하지 않으므로 HTML 에서 들어간 내용은 PPT 에서도 그대로 들어간다.
      34장 판에서 쓰던 '본문 18pt 고정·세로로 쌓기'는 버렸다 — 핵심 판은 한 장에 더 담아서 들어가지 않는다.

글꼴: Freesentation(HTML 덱과 같다). 굵기마다 face 이름이 따로라 굵은 글자는 'Freesentation 7 Bold' 처럼
      face 를 직접 지정하고 b 속성은 쓰지 않는다(겹쳐서 굵어지는 것 방지). 모든 run 에 latin·ea·cs 명시.

실행 (jang_retail-chatbot/발표 에서, 버전 고정 — R-1)
    node render_svgs.mjs            # 다이어그램·로고 SVG → PNG (SVG 가 바뀔 때)
    node measure_layout.mjs         # HTML → layout.json (HTML 이 바뀔 때)
    uv run --no-project --python 3.12 --with python-pptx==1.0.2 --with beautifulsoup4==4.12.3 build_pptx.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
HTML = HERE / "FMC_발표_핵심.html"
LAYOUT = HERE / "layout.json"
ASSETS = HERE / "pptx_assets"
TPL = HERE / "assets" / "template"
OUT = HERE / "FMC_발표.pptx"

SW, SH = 13.333, 7.5
PAGE_NAME = "쪽 번호"
FINE_NAME = "표지 잔글씨"  # 템플릿 그대로 작게 두는 표지 글자(과정명·주관 줄)


def IN(px: float) -> float:
    """HTML px → in (1280px = 13.333in)"""
    return px * SW / 1280.0


def PT(px: float) -> float:
    """HTML px → pt (1280px = 960pt)"""
    return round(px * 0.75, 2)


# 글자 크기 — _src/deck.css · deck-core.css 의 px 그대로
S_TAG, S_H1, S_MSG = PT(18), PT(36), PT(21)
S_UL, S_UL_SIDE = PT(24), PT(20)
S_TBL, S_NOTE, S_CALLOUT, S_FLOW, S_CAP = PT(21), PT(19), PT(20), PT(20), PT(18)
S_PAN_H, S_PAN_LI = PT(22), PT(21)
S_NUM_B, S_NUM_S = PT(35), PT(19)
S_CARD, S_CARD_B = PT(20), PT(26)
S_PHASE, S_LEG, S_LEG_SP, S_H2, S_PNO = PT(19), PT(19), PT(18), PT(22), PT(14)
MIN_PT = S_CAP  # 본문 최소 — HTML 18px

# 줄 높이(HTML line-height)
LH = 1.35
LH_UL, LH_PAN, LH_NOTE, LH_CALLOUT, LH_TBL, LH_MSG, LH_H1, LH_CARD = 1.38, 1.40, 1.40, 1.45, 1.35, 1.40, 1.25, 1.40

# 글꼴 — Freesentation 은 굵기마다 face 이름이 다르다(deck-core.css @font-face 와 같은 매핑)
F_REG = "Freesentation 4 Regular"
F_MED = "Freesentation 5 Medium"
F_BOLD = "Freesentation 7 Bold"
F_XB = "Freesentation 8 ExtraBold"
F_BLACK = "Freesentation 9 Black"
FACES = (F_REG, F_MED, F_BOLD, F_XB, F_BLACK)
MONO = "Consolas"  # 고정폭은 Windows·Mac PowerPoint 양쪽에 있는 것으로(Menlo 는 맥 전용)

# 색 — _src/deck-core.css 의 :root 와 같다(매치업 공통 템플릿 theme1.xml)
INK = RGBColor(0x1E, 0x1E, 0x1E)
MUTE = RGBColor(0x4A, 0x4A, 0x4A)
GRAY = RGBColor(0x6E, 0x6E, 0x6E)
GRAY_OFF = RGBColor(0x5A, 0x5A, 0x5A)  # 연회색 띠 위 글자(4.5:1 확보)
GRAY_A5 = RGBColor(0xA5, 0xA5, 0xA5)
LINE = RGBColor(0xD2, 0xD2, 0xD2)
SURF = RGBColor(0xF5, 0xF5, 0xF5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BG = WHITE
BRAND = RGBColor(0x1E, 0x44, 0xE6)
BRAND2 = RGBColor(0x3B, 0x5C, 0xE9)
PALE = RGBColor(0xD2, 0xE5, 0xFA)
PAGE_COLOR = GRAY
TBD_INK = RGBColor(0x3F, 0x4A, 0x54)  # .tbd 글자색
LEGEND_FILL = {  # 상태 색 — 화면 규칙 그대로
    "n": RGBColor(0x30, 0x41, 0x63),  # 끊김
    "d": RGBColor(0x51, 0x6C, 0x8D),  # 지연
    "r": RGBColor(0xA3, 0x20, 0x1A),  # 값 이상
    "g": RGBColor(0x5A, 0x60, 0x66),  # 정상
}
COVER_VEIL = RGBColor(0x1E, 0x1E, 0x1E)  # 표지 덮개 tx1 60%
COVER_BAND = RGBColor(0x17, 0x6E, 0xCF)  # 표지 띠 accent4 lumMod 50%, alpha 82%

# HTML svg data-dg → pptx_assets PNG 이름. 핵심 덱 5장은 '하는 일' 판(arch-roles)을 쓴다.
SVG_PNG = {"stopflow": "stopflow", "arch": "arch-roles", "aipath": "aipath", "azure": "azure"}

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"


# ── 글자 폭 — 실제 글꼴 파일로 잰다(검사기의 넘침 판정이 추측이 되지 않게) ──
FONT_FILES = {
    F_REG: "Freesentation-4Regular.ttf", F_MED: "Freesentation-5Medium.ttf",
    F_BOLD: "Freesentation-7Bold.ttf", F_XB: "Freesentation-8ExtraBold.ttf",
    F_BLACK: "Freesentation-9Black.ttf",
}
FONT_DIRS = (Path.home() / "Library/Fonts", Path("/Library/Fonts"))
REF_PX = 200
_loaded: dict[str, object] = {}


def _font(face: str):
    if face in _loaded:
        return _loaded[face]
    f = None
    try:
        from PIL import ImageFont

        for d in FONT_DIRS:
            p = d / FONT_FILES.get(face, "")
            if p.exists():
                f = ImageFont.truetype(str(p), REF_PX)
                break
    except Exception:
        f = None
    _loaded[face] = f
    return f


def cw(ch: str, bold: bool = False) -> float:
    """글꼴 파일이 없을 때 쓰는 어림값(em 단위)"""
    if ch == " ":
        return 0.28
    if ord(ch) >= 0x1100:
        return 0.95
    if ch in ".,:;'|!()[]/·":
        return 0.38
    return 0.60 if bold else 0.57


def text_w(s: str, size: float, bold: bool = False, face: str | None = None) -> float:
    """한 줄 글자 폭(in)"""
    f = _font(face or (F_BOLD if bold else F_REG))
    if f is not None:
        return f.getlength(s) / REF_PX * size / 72
    return sum(cw(c, bold) for c in s) * size / 72


def n_lines(s: str, width_in: float, size: float, bold: bool = False, face: str | None = None) -> int:
    usable = max(width_in * 0.99, 0.2)
    total = 0
    for part in s.split("\n"):
        cur, lines = 0.0, 1
        for wd in part.split(" "):
            ww, sp = text_w(wd, size, bold, face), text_w(" ", size, bold, face)
            if ww > usable:
                if cur > 0:
                    lines += 1
                lines += int(ww // usable)
                cur = ww % usable
                continue
            if cur == 0:
                cur = ww
            elif cur + sp + ww <= usable:
                cur += sp + ww
            else:
                lines += 1
                cur = ww
        total += lines
    return total


def paras_h(paras: list[dict], width_in: float, mx: float, my: float) -> float:
    """글상자 높이 추정 — 검사기(check_pptx.py)가 넘침을 볼 때 쓴다"""
    inner = width_in - 2 * mx
    h = 2 * my
    for p in paras:
        lh = p.get("lh", LH)
        h += n_lines(p["text"], inner - p.get("indent", 0.0), p["size"], p.get("bold", False),
                     p.get("face")) * p["size"] * lh / 72
    return h


# ── HTML → 문단(runs). run = (글자, 굵게, 고정폭, 미구현표시, 연하게) ──
def flat_runs(el, bold=False, mono=False, tbd=False, light=False):
    out = []
    for c in el.children:
        if isinstance(c, NavigableString):
            t = re.sub(r"\s+", " ", str(c))
            if t:
                out.append((t, bold, mono, tbd, light))
        elif isinstance(c, Tag):
            k = c.get("class", [])
            if c.name == "br":
                out.append(("\n", bold, mono, tbd, light))
            elif c.name in ("b", "strong"):
                out += flat_runs(c, True, mono, tbd, light)
            elif c.name == "i":  # 표지의 '강사'·'발표자'·'데모' 같은 꼬리표 — 본문보다 연하다
                out += flat_runs(c, False, False, tbd, True)
            elif c.name == "span" and "mono" in k:
                out += flat_runs(c, bold, True, tbd, light)
            elif c.name == "span" and "tbd" in k:
                out += flat_runs(c, True, mono, True, light)
            else:
                out += flat_runs(c, bold, mono, tbd, light)
    if out:
        out[0] = (out[0][0].lstrip(), *out[0][1:])
        out[-1] = (out[-1][0].rstrip(), *out[-1][1:])
    return [r for r in out if r[0] != ""]


def plain(runs) -> str:
    return "".join(r[0] for r in runs)


def txt(s: str, mono=False, light=False):
    return [(s, False, mono, False, light)]


def pad_labels(runs, n=2):
    """표지의 <i> 꼬리표(강사·발표자·데모)는 CSS margin-right 로 띄운다 — pptx 는 run 사이가 붙으므로 공백을 넣는다"""
    out = []
    for r in runs:
        out.append(r)
        if r[4] and not r[0].endswith(" "):
            out.append((" " * n, False, False, False, True))
    return out


def P(runs, size, color=INK, bold=False, **kw) -> dict:
    d = dict(runs=runs, text=plain(runs), size=size, color=color, bold=bold)
    d.update(kw)
    return d


def face_of(bold: bool, mono: bool, light: bool, face: str | None) -> str:
    if mono:
        return MONO
    if light:
        return F_MED
    if face:
        return face
    return F_BOLD if bold else F_REG


def set_fonts(run, mono: bool, face: str):
    run.font.name = face
    rPr = run._r.get_or_add_rPr()
    rPr.set("lang", "ko-KR")
    latin = rPr.find(f"{{{NS_A}}}latin")
    for tag in ("ea", "cs"):
        for old in rPr.findall(f"{{{NS_A}}}{tag}"):
            rPr.remove(old)
    anchor = latin
    for tag in ("ea", "cs"):
        e = etree.SubElement(rPr, f"{{{NS_A}}}{tag}")
        e.set("typeface", face)
        anchor.addnext(e)
        anchor = e


def fill_text(tf, paras, anchor, mx, my, align=PP_ALIGN.LEFT):
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(mx)
    tf.margin_top = tf.margin_bottom = Inches(my)
    # 한글을 아무 글자에서나 끊지 않는다 — HTML 의 word-break:keep-all 과 같게
    tf._bodyPr.set("eaLnBrk", "0")
    tf._bodyPr.set("hangingPunct", "0")
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = p.get("align", align)
        # 줄 높이는 HTML line-height 를 pt 로 못박는다(배수로 주면 글꼴 기본 간격에 다시 곱해진다)
        para.line_spacing = Pt(p["size"] * p.get("lh", LH))
        for text, bold, mono, tbd, light in p["runs"]:
            if text == "\n":
                para.add_line_break()
                continue
            r = para.add_run()
            r.text = text
            r.font.size = Pt(p["size"])
            r.font.bold = False  # 굵기는 face 로 낸다
            r.font.color.rgb = TBD_INK if (tbd and p["color"] is not WHITE) else p["color"]
            if tbd and p["color"] is not WHITE:
                # 아직 안 한 것 — HTML 의 점선 테두리를 글 흐름 안에서 내는 방법(점선 밑줄).
                # 별도 사각형으로 얹으면 줄바꿈 때 자리가 어긋나 글자를 덮는다.
                r._r.get_or_add_rPr().set("u", "dash")
            set_fonts(r, mono, face_of(bold or p.get("bold", False), mono, light, p.get("face")))


# ── 슬라이드 컨텍스트 ─────────────────────────────────────────────
def kids(el):
    return [c for c in el.children if isinstance(c, Tag)]


def cls(el):
    return el.get("class", [])


def step_of(el, inherited=0):
    v = el.get("data-step") if isinstance(el, Tag) else None
    return int(v) if v else inherited


class Ctx:
    def __init__(self, slide, sec, boxes: dict):
        self.slide = slide
        self.boxes = boxes
        self.steps: dict[int, list] = {}
        self.path: dict[int, str] = {}
        self._index(sec, "")

    def _index(self, el, p):
        for i, c in enumerate(kids(el)):
            q = f"{p}/{i}" if p else str(i)
            self.path[id(c)] = q
            self._index(c, q)

    def R(self, el):
        """요소의 실제 박스 → (x, y, w, h) in"""
        x, y, w, h = self.boxes[self.path[id(el)]]
        return IN(x), IN(y), IN(w), IN(h)

    def reg(self, shape, step):
        if step:
            self.steps.setdefault(step, []).append(shape)

    def box(self, x, y, w, h, paras, step=0, fill=None, line=None, line_w=1.0, anchor=MSO_ANCHOR.TOP,
            mx=0.0, my=0.0, align=PP_ALIGN.LEFT, name=None):
        if fill is None and line is None:
            sh = self.slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        else:
            sh = self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
            sh.shadow.inherit = False
            if fill is None:
                sh.fill.background()
            else:
                sh.fill.solid()
                sh.fill.fore_color.rgb = fill
            if line is None:
                sh.line.fill.background()
            else:
                sh.line.color.rgb = line
                sh.line.width = Pt(line_w)
        fill_text(sh.text_frame, paras, anchor, mx, my, align)
        if name:
            sh.name = name
        self.reg(sh, step)
        return sh

    def rect(self, x, y, w, h, fill=None, line=None, line_w=1.0, step=0, alpha=None):
        sh = self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.shadow.inherit = False
        if fill is None:
            sh.fill.background()
        else:
            sh.fill.solid()
            sh.fill.fore_color.rgb = fill
            if alpha is not None:
                set_alpha(sh, alpha)
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = line
            sh.line.width = Pt(line_w)
        self.reg(sh, step)
        return sh

    def pic(self, path: Path, x, y, w, h, step=0, border=False, crop=None):
        pic = self.slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
        if crop:
            pic.crop_left, pic.crop_right = crop
        if border:
            pic.line.color.rgb = LINE
            pic.line.width = Pt(1.0)
        self.reg(pic, step)
        return pic


def set_alpha(shape, pct: float):
    """채우기 투명도 — python-pptx 에 API 가 없어 <a:alpha>를 직접 넣는다. pct=불투명도(%)"""
    sf = shape.fill._xPr.find(f"{{{NS_A}}}solidFill")
    clr = sf.find(f"{{{NS_A}}}srgbClr")
    etree.SubElement(clr, f"{{{NS_A}}}alpha").set("val", str(int(pct * 1000)))


def img_of(name: str) -> tuple[Path, float]:
    from PIL import Image  # python-pptx 의존성(Pillow)

    p = ASSETS / name
    with Image.open(p) as im:
        return p, im.height / im.width


# ── 블록 렌더러 — 모두 '잰 자리에 놓기'만 한다 ─────────────────────
def bullet(ctx, x, y, size, color, step, pad=IN(3), top_em=0.62, side=IN(9)):
    """ul.b li:before — 글머리 네모"""
    ctx.rect(x + pad, y + size * top_em / 72, side, side, color, step=step)


def r_ul(ctx, el, step, size=S_UL, color=INK, bucolor=BRAND2, lh=LH_UL, pad=IN(24), bside=IN(9), btop=0.62):
    for li in kids(el):
        st = step_of(li, step)
        x, y, w, h = ctx.R(li)
        bullet(ctx, x, y, size, bucolor, st, top_em=btop, side=bside)
        ctx.box(x + pad, y, w - pad, h + IN(2), [P(flat_runs(li), size, color, lh=lh)], st)


def r_table(ctx, el, step):
    for th in el.select("thead th"):
        x, y, w, h = ctx.R(th)
        ctx.box(x, y, w, h, [P(flat_runs(th), S_TBL, INK, bold=True, face=F_XB, lh=LH_TBL)], 0,
                fill=PALE, anchor=MSO_ANCHOR.MIDDLE, mx=IN(12), my=IN(7))
        ctx.rect(x, y + h - IN(3), w, IN(3), BRAND)  # .t th{border-bottom:3px solid var(--brand)}
    for tr in el.select("tbody tr"):
        st = step_of(tr, step)
        for ci, td in enumerate(tr.find_all("td", recursive=False)):
            x, y, w, h = ctx.R(td)
            ctx.box(x, y, w, h + IN(2), [P(flat_runs(td), S_TBL, INK, bold=ci == 0, lh=LH_TBL)], st,
                    mx=IN(12), my=IN(10))
            ctx.rect(x, y + h - IN(1), w, IN(1), LINE, step=st)  # .t td{border-bottom:1px solid var(--line)}


def r_note(ctx, el, step):
    x, y, w, h = ctx.R(el)
    ctx.box(x, y, w, h + IN(2), [P(flat_runs(el), S_NOTE, MUTE, lh=LH_NOTE)], step)


def r_callout(ctx, el, step):
    x, y, w, h = ctx.R(el)
    ctx.box(x, y, w, h, [P(flat_runs(el), S_CALLOUT, INK, lh=LH_CALLOUT)], step, fill=WHITE, line=LINE, line_w=1.5,
            anchor=MSO_ANCHOR.MIDDLE, mx=IN(16), my=IN(10))
    ctx.rect(x, y, IN(7), h, BRAND, step=step)  # border-left:7px solid var(--brand)


def r_flowline(ctx, el, step):
    for it in kids(el):
        st = step_of(it, step)
        x, y, w, h = ctx.R(it)
        runs = flat_runs(it)
        if it.name == "span":
            ctx.box(x, y, w, h, [P(runs, S_FLOW, INK, bold=True, align=PP_ALIGN.CENTER)], st, fill=WHITE, line=LINE,
                    line_w=1.5, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
            ctx.rect(x, y, w, IN(4), BRAND, step=st)  # border-top:4px solid var(--brand)
        else:  # 화살표 — 글리프 하나라 상자를 딱 맞추면 줄바꿈이 난다. 가운데를 유지한 채 넓힌다
            ctx.box(x - IN(12), y - IN(4), w + IN(24), h + IN(8),
                    [P(runs, S_FLOW, GRAY, bold=True, align=PP_ALIGN.CENTER)], st,
                    anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)


def r_phase(ctx, el, step):
    for s in kids(el):
        on = "on" in cls(s)
        st = step_of(s, step)
        x, y, w, h = ctx.R(s)
        ctx.box(x, y, w, h, [P(flat_runs(s), S_PHASE, INK if on else GRAY_OFF, bold=True, align=PP_ALIGN.CENTER)], st,
                fill=PALE if on else WHITE, line=LINE, line_w=0.75, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
        ctx.rect(x, y, w, IN(4), BRAND if on else LINE, step=st)


def r_nums(ctx, el, step):
    for it in kids(el):
        st = step_of(it, step)
        x, y, w, h = ctx.R(it)
        ctx.rect(x, y, w, h, SURF, LINE, 0.75, st)
        ctx.rect(x, y, w, IN(6), BRAND, step=st)  # border-top:6px solid var(--brand)
        bx, by, bw, bh = ctx.R(it.find("b"))
        ctx.box(bx, by, bw, bh + IN(2), [P(flat_runs(it.find("b")), S_NUM_B, INK, bold=True, face=F_XB, lh=1.12)], st)
        sx, sy, sw, sh_ = ctx.R(it.find("span"))
        ctx.box(sx, sy, sw, sh_ + IN(2), [P(flat_runs(it.find("span")), S_NUM_S, MUTE, lh=1.36)], st)


def r_pan(ctx, el, step):
    st = step_of(el, step)
    off = "off" in cls(el)
    x, y, w, h = ctx.R(el)
    ctx.rect(x, y, w, h, WHITE, LINE, 0.75, st)
    ctx.rect(x, y, w, IN(5), GRAY_A5 if off else BRAND, step=st)  # border-top:5px
    h2 = el.find("h2")
    hx, hy, hw, hh = ctx.R(h2)
    ctx.box(hx, hy, hw, hh, [P(flat_runs(h2), S_PAN_H, INK, bold=True, face=F_XB)], st)
    ctx.rect(hx, hy + hh - IN(1), hw, IN(1), LINE, step=st)  # h2{border-bottom:1px solid var(--line)}
    r_ul(ctx, el.find("ul"), st, size=S_PAN_LI, lh=LH_PAN, pad=IN(22), bside=IN(8), btop=0.56,
         bucolor=GRAY_A5 if off else BRAND2)


def r_cards(ctx, el, step):
    for c in kids(el):
        st = step_of(c, step)
        x, y, w, h = ctx.R(c)
        ctx.rect(x, y, w, h, WHITE, LINE, 0.75, st)
        ctx.rect(x, y, IN(6), h, BRAND, step=st)  # border-left:6px solid var(--brand)
        b = c.find("b")
        bx, by, bw, bh = ctx.R(b)
        ctx.box(bx, by, bw + IN(6), bh, [P(flat_runs(b), S_CARD_B, BRAND, bold=True, face=F_XB, lh=1.5)], st)
        for dt, dd in zip(c.find_all("dt"), c.find_all("dd")):
            dcl = cls(dd)
            for node, para in ((dt, P(flat_runs(dt), S_CARD, GRAY, bold=True, lh=LH_CARD)),
                               (dd, P(flat_runs(dd), S_CARD, MUTE if "fix" in dcl else INK,
                                      bold="learn" in dcl, lh=LH_CARD))):
                nx, ny, nw, nh = ctx.R(node)
                ctx.box(nx, ny, nw, nh + IN(2), [para], st)


def r_legend(ctx, el, step):
    """상태 색 범례 — 글 · 색칩 · 글. 글자 마디는 칩 사이 빈 자리에 넣는다"""
    lx, ly, lw, lh_ = ctx.R(el)
    chips = kids(el)
    first = ctx.R(chips[0])
    last = ctx.R(chips[-1])
    texts = [re.sub(r"\s+", " ", str(c)).strip() for c in el.children if isinstance(c, NavigableString)]
    texts = [t for t in texts if t]
    if texts:
        ctx.box(lx, ly, first[0] - lx, lh_, [P(txt(texts[0]), S_LEG, MUTE)], step, anchor=MSO_ANCHOR.MIDDLE)
    for c in chips:
        x, y, w, h = ctx.R(c)
        ctx.box(x, y, w, h, [P(flat_runs(c), S_LEG_SP, WHITE, bold=True, align=PP_ALIGN.CENTER)], step,
                fill=LEGEND_FILL[cls(c)[0]], anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
    if len(texts) > 1:
        tx = last[0] + last[2] + IN(10)
        ctx.box(tx, ly, lx + lw - tx, lh_, [P(txt(texts[-1]), S_LEG, MUTE)], step, anchor=MSO_ANCHOR.MIDDLE)


def r_figure(ctx, el, step):
    st = step_of(el, step)
    img = el.find("img")
    p, a = img_of("monitor.jpg")
    x, y, w, h = ctx.R(img)
    ctx.pic(p, x, y, w, w * a, st, border=True)
    cap = el.find("figcaption")
    if cap:
        cx, cy, cw_, ch_ = ctx.R(cap)
        ctx.box(cx, cy, cw_, ch_ + IN(2), [P(flat_runs(cap), S_CAP, GRAY, lh=1.35)], st)


def r_dg(ctx, el, step):
    svg = el.find("svg")
    p, a = img_of(f"diagram-{SVG_PNG[svg['data-dg']]}.png")
    x, y, w, h = ctx.R(svg)
    ctx.pic(p, x, y, w, w * a, step)


def block(ctx, el, step=0):
    step = step_of(el, step)
    c = cls(el)
    n = el.name
    if n == "ul":
        r_ul(ctx, el, step, size=S_UL_SIDE if el.find_parent(class_="shotwide") else S_UL)
    elif n == "table":
        r_table(ctx, el, step)
    elif n == "figure":
        r_figure(ctx, el, step)
    elif n == "p" and "note" in c:
        r_note(ctx, el, step)
    elif "callout" in c:
        r_callout(ctx, el, step)
    elif "flowline" in c:
        r_flowline(ctx, el, step)
    elif "phase" in c:
        r_phase(ctx, el, step)
    elif "nums" in c:
        r_nums(ctx, el, step)
    elif "pan" in c:
        r_pan(ctx, el, step)
    elif "cards" in c:
        r_cards(ctx, el, step)
    elif "legend" in c:
        r_legend(ctx, el, step)
    elif "dgwrap" in c:
        r_dg(ctx, el, step)
    else:  # 묶음(.shotwide·.cols·일반 div) — 자식을 각자 잰 자리에 놓는다
        for ch in kids(el):
            block(ctx, ch, step)


# ── 슬라이드 ─────────────────────────────────────────────────────
def put_title(slide, paras, x, y, w, h, mx=0.0, my=0.0):
    t = slide.shapes.title
    t.left, t.top, t.width, t.height = Inches(x), Inches(y), Inches(w), Inches(h)
    fill_text(t.text_frame, paras, MSO_ANCHOR.TOP, mx, my, paras[0].get("align", PP_ALIGN.LEFT))
    return t


def title_to_front(slide):
    """제목 자리표시자는 레이아웃에서 spTree 맨 앞에 있다 — 표지에서는 사진·띠에 가리므로 맨 뒤로 옮긴다"""
    sp = slide.shapes.title._element
    tree = sp.getparent()
    tree.remove(sp)
    tree.append(sp)


def draw_cover_tbd(ctx, sp, step=0):
    """표지의 .tbd — 혼자 한 줄을 차지하므로 점선 사각형으로 그린다(글상자보다 여백을 둬 글자에 닿지 않게).
    본문의 .tbd 는 사각형을 쓰지 않는다 — 줄바꿈을 따라가지 못해 옆 줄 글자를 덮는다(점선 밑줄로 낸다)."""
    from pptx.enum.dml import MSO_LINE_DASH_STYLE

    x, y, w, h = ctx.R(sp)
    r = ctx.rect(x - 0.08, y - 0.06, w + 0.16, h + 0.12, None, WHITE, 1.5, step)
    r.line.dash_style = MSO_LINE_DASH_STYLE.DASH


def layout_slide(slide, sec, ctx):
    tag = sec.select_one(".tag")
    if tag:
        x, y, w, h = ctx.R(tag)
        ctx.rect(x, y + IN(3), IN(6), h - IN(6), BRAND)  # .tag:before
        ctx.box(x + IN(15), y, w - IN(15), h + IN(2), [P(flat_runs(tag), S_TAG, GRAY, bold=True)])
    h1 = sec.find("h1")
    x, y, w, h = ctx.R(h1)
    put_title(slide, [P(flat_runs(h1), S_H1, BRAND, bold=True, face=F_XB, lh=LH_H1)], x, y, w, h + IN(4))
    msg = sec.find("p", class_="msg", recursive=False)
    if msg:
        x, y, w, h = ctx.R(msg)
        ctx.rect(x, y, IN(4), h, BRAND2)  # border-left:4px solid var(--brand2)
        ctx.box(x + IN(12), y, w - IN(12), h + IN(2), [P(flat_runs(msg), S_MSG, MUTE, face=F_MED, lh=LH_MSG)])
    for ch in kids(sec.select_one(".body")):
        block(ctx, ch)


def layout_cover(slide, sec, ctx, end: bool):
    """매치업 공통 PPT 템플릿 표지(그리고 같은 꼴의 마지막 장)"""
    cvr = sec.select_one(".cvr")
    px, py, pwd, phh = ctx.R(cvr.select_one(".cvr-photo"))
    # 원본을 좌 21.187% · 우 6.875% 잘라 쓴다(템플릿 srcRect)
    ctx.pic(TPL / "cover-photo.jpg", px, py, pwd, phh, crop=(0.21187, 0.06875))
    for sel, color, alpha in ((".cvr-veil", COVER_VEIL, 60), (".cvr-bandbase", COVER_VEIL, 60),
                              (".cvr-band", COVER_BAND, 82)):
        x, y, w, h = ctx.R(cvr.select_one(sel))
        ctx.rect(x, y, w, h, color, alpha=alpha)
    # 과정명 — <b>가 display:block 이라 두 줄(문단 2개)이다
    course = cvr.select_one(".cv-course")
    x, y, w, h = ctx.R(course)
    head = [c for c in course.children if not (isinstance(c, Tag) and c.name == "b")]
    head_runs = [r for c in head for r in ([(re.sub(r"\s+", " ", str(c)).strip(), False, False, False, False)]
                                           if isinstance(c, NavigableString) else flat_runs(c))]
    ctx.box(x, y, w, h + IN(4),
            [P([r for r in head_runs if r[0]], PT(18.7), INK, align=PP_ALIGN.RIGHT, face=F_MED, lh=1.5),
             P(flat_runs(course.find("b")), PT(18.7), INK, bold=True, align=PP_ALIGN.RIGHT, lh=1.5)],
            align=PP_ALIGN.RIGHT, name=FINE_NAME)
    h1 = cvr.find("h1")
    x, y, w, h = ctx.R(h1)
    put_title(slide, [P(flat_runs(h1), PT(64), WHITE, bold=True, face=F_BLACK, lh=1.18)], x, y, w + IN(60), h + IN(6))
    sub = cvr.select_one(".cv-sub")
    if sub:
        x, y, w, h = ctx.R(sub)
        if "cv-url" in cls(sub):  # 데모 주소 — 꼬리표만 본문 글꼴, 주소는 고정폭
            runs = [(t, b, not lt, d, lt) for t, b, m, d, lt in pad_labels(flat_runs(sub), 3)]
            para = P(runs, PT(22), WHITE, lh=1.45)
        else:
            para = P(flat_runs(sub), PT(24), WHITE, face=F_MED, lh=1.45)
        ctx.box(x, y, w + IN(60), h + IN(4), [para], step_of(sub))
    who = cvr.select_one(".cv-who")
    if who:
        x, y, w, h = ctx.R(who)
        ctx.box(x, y, w, h + IN(4),
                [P(pad_labels(flat_runs(who)), PT(24), WHITE, bold=True, align=PP_ALIGN.RIGHT, lh=1.5)],
                step_of(who), align=PP_ALIGN.RIGHT)
    note = cvr.select_one(".cv-note")
    if note:
        # 글자를 점선 상자(.tbd) 한가운데에 맞춘다
        sp = note.select_one("span.tbd")
        x, y, w, h = ctx.R(sp or note)
        ctx.box(x, y, w, h, [P(flat_runs(note), PT(18), WHITE, bold=True, lh=1.35)], step_of(note),
                anchor=MSO_ANCHOR.MIDDLE, mx=IN(8))
        if sp is not None:
            draw_cover_tbd(ctx, sp, step_of(note))
    for sel in (".cv-host", ".cv-bar"):
        el = cvr.select_one(sel)
        if el is None:
            continue
        x, y, w, h = ctx.R(el)
        # 오른쪽 맞춤이라 글자 끝이 바로 옆 로고에 닿는다 — 8px 띄운다
        ctx.box(x, y, w - IN(8), h + IN(2), [P(txt(el.get_text(strip=True)), PT(13.3), INK,
                                               align=PP_ALIGN.RIGHT, lh=1.6)],
                align=PP_ALIGN.RIGHT, name=FINE_NAME)
    for sel, nm in ((".cv-logo1", "logo-mark"), (".cv-logo2", "logo-wide")):
        el = cvr.select_one(sel)
        if el is None:
            continue
        x, y, w, h = ctx.R(el)
        p, a = img_of(f"{nm}.png")
        ctx.pic(p, x, y, w, w * a)
    title_to_front(slide)  # 사진·띠보다 위로


def add_transition_and_timing(slide, steps: dict[int, list]):
    sld = slide._element
    # 전환: fade. 단순(2006 PresentationML) 요소라 PowerPoint 2007 이상에서 열린다.
    tr = etree.SubElement(sld, f"{{{NS_P}}}transition")
    tr.set("spd", "med")
    etree.SubElement(tr, f"{{{NS_P}}}fade")
    if not steps:
        return
    nid = [2]

    def nxt():
        nid[0] += 1
        return nid[0]

    clicks, bld = [], []
    for st in sorted(steps):
        effects = []
        for k, sh in enumerate(steps[st]):
            spid = sh.shape_id
            node = "clickEffect" if k == 0 else "withEffect"
            effects.append(
                f'<p:par><p:cTn id="{nxt()}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" grpId="0" nodeType="{node}">'
                f'<p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
                f'<p:set><p:cBhvr><p:cTn id="{nxt()}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
                f'<p:to><p:strVal val="visible"/></p:to></p:set>'
                f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{nxt()}" dur="400"/>'
                f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
                f"</p:childTnLst></p:cTn></p:par>"
            )
            if sh.shape_type is not None and sh._element.tag.endswith("}sp"):
                bld.append(f'<p:bldP spid="{spid}" grpId="0" animBg="1"/>')
        outer, inner = nxt(), nxt()
        clicks.append(
            f'<p:par><p:cTn id="{outer}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{inner}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            + "".join(effects)
            + "</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>"
        )
    xml = (
        f'<p:timing xmlns:p="{NS_P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
        f'<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
        + "".join(clicks)
        + '</p:childTnLst></p:cTn><p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>'
        "</p:childTnLst></p:cTn></p:par></p:tnLst>"
        + (f"<p:bldLst>{''.join(bld)}</p:bldLst>" if bld else "")
        + "</p:timing>"
    )
    sld.append(etree.fromstring(xml))


def main() -> int:
    soup = BeautifulSoup(HTML.read_text(encoding="utf8"), "html.parser")
    secs = soup.select("#stage > section.slide")
    measured = json.loads(LAYOUT.read_text(encoding="utf8"))
    if len(measured) != len(secs):
        print(f"layout.json 이 {len(measured)}장, HTML 이 {len(secs)}장 — measure_layout.mjs 를 다시 돌려라")
        return 1
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    layout = prs.slide_layouts[5]  # Title Only
    for i, (sec, m) in enumerate(zip(secs, measured)):
        slide = prs.slides.add_slide(layout)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = BG
        ctx = Ctx(slide, sec, m["boxes"])
        cover = "cover-slide" in sec.get("class", [])
        if cover:
            layout_cover(slide, sec, ctx, end=i == len(secs) - 1)
        else:
            layout_slide(slide, sec, ctx)
        # 쪽 번호 — HTML 의 .pno 를 그대로 옮긴다(마지막 장은 .pno 가 없어 넣지 않는다)
        pno = sec.select_one(".pno")
        if pno is not None:
            x, y, w, h = ctx.R(pno)
            ctx.box(x - IN(10), y, w + IN(10), h + IN(4),
                    [P(txt(pno.get_text(strip=True)), S_PNO, PAGE_COLOR, align=PP_ALIGN.RIGHT, lh=1.0)],
                    align=PP_ALIGN.RIGHT, name=PAGE_NAME)
        add_transition_and_timing(slide, ctx.steps)
        print(f"slide {i + 1:2d} {'표지' if cover else '본문'} · 도형 {len(slide.shapes):3d} · 단계 {len(ctx.steps)}")
    prs.save(str(OUT))
    print(f"saved {OUT} ({OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
