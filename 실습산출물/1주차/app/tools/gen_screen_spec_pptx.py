"""W1-P3-03 화면설계서 PPT 생성기 — FMC 모니터링 (캡처 PNG + boxes.json + 화면 명세 → .pptx, 그리고 역검증).

출처: 실습산출물/1주차/app/tools/gen_screen_spec_pptx.py (리테일, J-6 복사)
    그대로 가져온 것: 글자 폭 추정·도형·표 도우미(text_em ~ header_bar), 번호 마커 배치, 넘침 검사
    바꾼 것: 화면 명세(SCREENS: FMC SCR-01~04), 관련 FR → 관련 AC(FMC-Fnnn-ACn), 경로(app/services/fmc-web),
            번호 마커 위치 키(testid@상태 — 끊김 요소를 가리키게), 역검증에 끊김 색 검사(회색·흰색 0건) 추가

입력
    P3_설계/screens/SCR-0n.png              — 1440×900 캡처(app/services/fmc-web `npm run capture`)
    P3_설계/screens/SCR-0n.boxes.json       — data-testid(및 testid@상태) → 요소 위치(CSS px). 번호 마커 위치
    P3_설계/screens/SCR-0n.commcheck.json   — 끊김·지연 표시의 실제 계산 색 검사 결과(capture가 만든다)
    app/services/fmc-web/src/styles/comm.css — 끊김·지연 전용 색(정적 검사)
    이 파일의 SCREENS                      — 화면별 구성요소(번호·요소·설명·data-testid)·이벤트·호출 API·관련 AC
        AC는 산출물/sdd/01_planning/01_feature/fmc_feature_spec.md, API는 P3_설계/W1-P3-01_아키텍처설계서.md §5.3·P3_설계/api/*.yaml 기준
출력
    P3_설계/W1-P3-03_화면설계서.pptx — 16:9, 표지 1 + 화면 목록 1 + 화면별 4 = 6장

실행 (1주차 산출물 루트 jang_retail-chatbot/실습산출물/1주차 에서, python-pptx 버전 고정 — R-1)
    uv run --no-project --python 3.12 --with python-pptx==1.0.2 app/tools/gen_screen_spec_pptx.py --verify
--verify 판정 (PPT를 다시 읽어 검사, 결과 표 출력, 종료 코드 0=PASS / 1=FAIL)
    - 슬라이드 수 = 2 + 화면 수(4) = 6, 16:9
    - 화면 슬라이드마다 SCR ID 텍스트·그림·표·"관련 AC"·"호출 API"가 있고, 번호 마커 수 = 표 행 수
    - 표의 data-testid가 boxes.json에서 화면에 보이고, 소스(app/services/fmc-web/src)에 grep으로 존재
    - 도형이 슬라이드 경계 안, 표·글상자 예상 높이가 영역을 넘지 않음
    - 끊김 색: comm.css 색 값에 무채색(R·G·B 최대-최소 ≤ 24) 0건, SCR-0n.commcheck.json 무채색 0건 (FMC-F008-AC1)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# ── 경로(1주차 산출물 루트 기준) ────────────────────────────────
SCREENS_DIR = Path("P3_설계/screens")
OUT = Path("P3_설계/W1-P3-03_화면설계서.pptx")
WEB_SRC = Path("app/services/fmc-web/src")
COMM_CSS = WEB_SRC / "styles/comm.css"

# ── 슬라이드 치수(16:9) ─────────────────────────────────────────
SLIDE_W, SLIDE_H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.35)
HEADER_H = Inches(0.85)
IMG_W = Inches(7.1)  # 캡처 1440×900 → 7.1in × 4.4375in
VIEW_W, VIEW_H = 1440, 900

# ── 색 ───────────────────────────────────────────────────────────
ACCENT = RGBColor(0x2E, 0x2E, 0x2E)  # 진회색 — 화면의 현재 탭·주 버튼과 같은 색(2026-11-27 색 개정 2)
MARKER = RGBColor(0x11, 0x11, 0x11)  # 번호 마커는 검정 — 화면의 청록(지연·끊김)·적색(이상·재인증)과 헷갈리지 않게
TEXT = RGBColor(0x1D, 0x23, 0x30)
MUTED = RGBColor(0x5D, 0x66, 0x76)
HEAD_BG = RGBColor(0xE4, 0xE4, 0xE4)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Apple SD Gothic Neo"
MONO = "Menlo"

# ── 화면 명세 ────────────────────────────────────────────────────
# elements: (요소명, 설명, data-testid[, 마커 위치 키]) — 순서대로 번호 1, 2, 3… 이 붙는다.
#   마커 위치 키는 boxes.json 키(예: equipment-card@comm = 끊김 상태 장비 행). 없으면 data-testid의 첫 보이는 요소.
SCREENS: list[dict] = [
    {
        "id": "SCR-01",
        "name": "모니터링 (통신 끊김 상황)",
        "path": "/monitor?s=linkdown",
        "user": "수집 운영자·설비 엔지니어",
        "acs": ["FMC-F008-AC1", "FMC-F008-AC2", "FMC-F007-AC3", "FMC-F001-AC1", "FMC-F001-AC2", "FMC-F002-AC3", "FMC-F002-AC5"],
        "elements": [
            ("상황 선택(시연)", "정상·장비 이상·재인증·통신 끊김 4가지. 운영은 판정 결과로 바뀜", "scenario-switch"),
            ("상단 상태", "정상은 글자만. 끊김이면 진청록 바탕 점멸(흰 글자 아님)", "status-pill"),
            ("가상 데이터 표시", "모든 화면 상단 고정", "virtual-badge"),
            ("배너", "끊김: 구간·마지막 수신·근거·담당 / 이상: 7항목", "alarm-banner"),
            ("장비 행", "8대 표(장비·상태·최근 수신·LOT). 끊김 행 청록·상태 점멸, 지연 행 청록 점선", "equipment-card", "equipment-card@comm"),
            ("장비 그림", "2D 그림(시제품 E 3D 대신)", "equipment-schematic"),
            ("센서 라벨", "끊김: '미수신 · 마지막 값'(청록)", "sensor-label"),
            ("통신 선", "장비 PC→수집기, 끊김이면 청록 점선", "lan-link"),
            ("수집 경로 줄", "구간별 heartbeat 나이/기대 주기", "path-strip"),
            ("구간 상자", "LINK-03 끊김(×6.0)", "path-hop", "path-hop@comm"),
            ("상태 전이 기록", "최근 3건, 끊김·지연 행은 청록", "event-log"),
            ("판단 근거", "구간별 나이·규칙·미수신 매수·담당", "comm-evidence"),
            ("복구 확인", "시연용 버튼(조치 기록 API 미정)", "recover-button"),
        ],
        "events": [
            "15초마다 장비 목록 조회 → 상태별 장비 행·배너·패널 갱신(목업은 고정 JSON)",
            "장비 행 클릭 → 그 장비의 경로·판정 조회 / 조치·재개 승인 → 기록 API 미정",
            "보조 캡처: screens/SCR-01-normal·-anomaly·-requal.png(정상·장비 이상·재인증)",
        ],
        "apis": [
            "GET /api/fmc/equipment · GET /api/fmc/equipment/{id}/path",
            "GET /api/fmc/equipment/{id}/judgement([제안] 경로) · GET /api/fmc/alerts",
        ],
    },
    {
        "id": "SCR-02",
        "name": "수집 경로 지도 (D안)",
        "path": "/path-map",
        "user": "수집 운영자",
        "acs": ["FMC-F001-AC1", "FMC-F001-AC2", "FMC-F008-AC1", "FMC-F007-AC3"],
        "elements": [
            ("설비 선택", "전체 8대 또는 1대", "pathmap-equipment"),
            ("이상 설비만", "지연·끊김 구간이 있는 설비만", "pathmap-filter-abnormal"),
            ("범례", "정상 ≤×2 · 지연 >×2 · 끊김 >×5", "pathmap-legend"),
            ("경로 줄", "가상 공장›라인 1›설비›구간", "pathmap-breadcrumb"),
            ("설비 경로 행", "장비 PC→통신→수집기→Bronze→Silver→Gold", "pathmap-row"),
            ("구간 상자", "상태 색·나이. 클릭하면 근거", "pathmap-hop", "pathmap-hop@comm"),
            ("의심 구간", "fmc-data 진단 결과·담당", "pathmap-suspect"),
            ("판정 근거 패널", "마지막 수신·기대 주기·경과 배수", "pathmap-detail"),
            ("판정 문장", "경과 = 기대 × 배수 → 결론", "pathmap-judge"),
            ("흐름 재생", "한 칸씩 진행, 의심 구간에서 멈춤", "pathmap-replay"),
            ("재생 결과", "'LINK-03에서 멈췄습니다(끊김)'", "pathmap-replay-msg"),
            ("가상 데이터 표시", "상단 고정", "virtual-badge"),
        ],
        "events": [
            "진입 → 설비 8대 경로 조회. 필터·설비 선택은 화면 안에서 거름",
            "구간 클릭 → 경로 줄·근거 패널 갱신 / 흐름 재생 → 250 ms마다 한 칸",
            "시제품 D의 렌더러·suspect() 규칙은 쓰지 않음(판정은 fmc-data)",
        ],
        "apis": [
            "GET /api/fmc/equipment · GET /api/fmc/equipment/{id}/path",
        ],
    },
    {
        "id": "SCR-03",
        "name": "질문 창 (질문 4가지)",
        "path": "/chat",
        "user": "수집 운영자·신입 지원 인력",
        "acs": ["FMC-F006-AC1", "FMC-F003-AC1", "FMC-F004-AC1", "FMC-F004-AC2", "FMC-F005-AC1", "FMC-F007-AC3"],
        "elements": [
            ("질문 행", "보낸 질문", "msg-user"),
            ("답 행", "token 이벤트를 이어 붙여 스트리밍", "msg-assistant"),
            ("가상 데이터 표시", "답마다 1개", "msg-virtual-badge"),
            ("구간 상태(①)", "장비 PC·LINK·수집기 나이·판정", "diag-hops"),
            ("실행한 SQL(②)", "검사기 통과한 SELECT 1문장", "sql-block"),
            ("SQL 결과(②)", "결과 행 · 읽기 전용·1,000행·5초", "sql-result"),
            ("출처 칩", "citation 이벤트(도구·SQL·문서)", "citation-chip"),
            ("인용 펼침", "칩 클릭 → 출처·snippet", "citation-snippet"),
            ("차단 메시지(④)", "거절 사유·DB 호출 0회", "block-message"),
            ("대표 질문", "질문 4가지 원클릭", "suggestion-chip"),
            ("처리 과정", "agent 이벤트(router·diag_agent·nl2sql_agent·faq_agent·critic)", "agent-steps"),
            ("SSE 이벤트 수", "agent·citation·token·done·error 누적", "sse-counts"),
            ("입력창·보내기", "스트리밍 중 비활성(chat-send)", "chat-input"),
        ],
        "events": [
            "보내기 → agent… → citation(근거 먼저) → token… → done / 실패 시 error",
            "done.sql 있으면 SQL 표시, done.refusal(sql_rejected)이면 차단 메시지",
            "목업 SSE는 브라우저 안에서 같은 순서로 흉내(src/api/mock.ts)",
        ],
        "apis": [
            "POST /api/chat/stream (SSE 5종, chat.yaml) → chat-service → POST /v1/agent/stream",
        ],
    },
    {
        "id": "SCR-04",
        "name": "알람·상태 전이 이력",
        "path": "/history",
        "user": "수집 운영자·설비 엔지니어",
        "acs": ["FMC-F001-AC4", "FMC-F008-AC1", "FMC-F007-AC3"],
        "elements": [
            ("종류 필터", "전체·경로(통신)·값 이상·재인증", "history-filter"),
            ("설비 선택", "설비별로 거름", "history-equipment"),
            ("건수 요약", "종류별 건수·조회 기간(가상)", "history-summary"),
            ("이력 표", "ops.alert 행(최근 순)", "history-table"),
            ("이력 행", "끊김·지연 전이는 청록 행", "history-row", "history-row@comm"),
            ("이전 → 이후", "상태 태그(끊김은 진청록 바탕, 지연은 청록 점선)", "history-transition"),
            ("상세", "설비·구간·이전·이후·시각 5항목+담당", "history-detail"),
            ("같은 구간 흐름", "같은 설비·구간의 전이 순서", "history-timeline"),
            ("가상 데이터 표시", "상단 고정", "virtual-badge"),
        ],
        "events": [
            "진입 → 이력 조회. 설비 변경은 equipment_id로 다시 조회, 종류는 화면에서 거름",
            "행 클릭 → 상세·같은 구간 흐름 표시",
            "값 이상 알람 칼럼은 W1-P3-02 G-6(미정) → 지금은 message 칸",
        ],
        "apis": [
            "GET /api/fmc/alerts?equipment_id=&since=&until=&limit= (fmc-data.yaml listAlerts)",
        ],
    },
]


# ── 글자 폭 추정(넘침 검사용) ────────────────────────────────────
def text_em(s: str) -> float:
    """글자 폭 합(em). 한글·이모지는 1em, ASCII는 0.55em로 어림한다."""
    return sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in s)


def est_lines(s: str, width_in: float, pt: float) -> int:
    usable = max(width_in - 0.12, 0.1)  # 셀 좌우 여백
    lines = 0
    for part in s.split("\n"):
        lines += max(1, math.ceil(text_em(part) * pt / 72 / usable))
    return lines


def est_height_in(lines: int, pt: float, pad: float = 0.08) -> float:
    return lines * pt * 1.25 / 72 + pad


# ── 도형 도우미 ──────────────────────────────────────────────────
def add_text(slide, x, y, w, h, text, size=12, bold=False, color=TEXT, font=FONT, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    lines = text if isinstance(text, list) else [text]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = line
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
        r.font.name = font
    return box


def style_cell(cell, text, size=9, bold=False, color=TEXT, font=FONT, fill=None, align=PP_ALIGN.LEFT):
    cell.text = ""
    tf = cell.text_frame
    tf.word_wrap = True
    cell.margin_left = cell.margin_right = Inches(0.05)
    cell.margin_top = cell.margin_bottom = Inches(0.03)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    r.font.name = font
    if fill is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
    else:
        cell.fill.solid()
        cell.fill.fore_color.rgb = WHITE


def add_table(slide, x, y, col_w_in: list[float], header: list[str], rows: list[list[str]], size=9, mono_cols=(), center_cols=()):
    """표를 만들고 행 높이를 글자 수로 추정해 지정한다. (표 객체, 예상 높이 in) 반환"""
    heights = [est_height_in(1, size)]
    for row in rows:
        heights.append(max(est_height_in(est_lines(c, w, size), size) for c, w in zip(row, col_w_in)))
    total_h = sum(heights)
    gt = slide.shapes.add_table(len(rows) + 1, len(header), x, y, Inches(sum(col_w_in)), Inches(total_h))
    tbl = gt.table
    for j, w in enumerate(col_w_in):
        tbl.columns[j].width = Inches(w)
    for i, h in enumerate(heights):
        tbl.rows[i].height = Inches(h)
    for j, htext in enumerate(header):
        style_cell(tbl.cell(0, j), htext, size=size, bold=True, fill=HEAD_BG, align=PP_ALIGN.CENTER)
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            style_cell(
                tbl.cell(i, j),
                val,
                size=size,
                font=MONO if j in mono_cols else FONT,
                bold=j in center_cols,
                align=PP_ALIGN.CENTER if j in center_cols else PP_ALIGN.LEFT,
            )
    return gt, total_h


def header_bar(slide, title: str, right: str = ""):
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    add_text(slide, MARGIN, Inches(0.2), Inches(8.5), Inches(0.5), title, size=22, bold=True)
    if right:
        add_text(slide, Inches(8.9), Inches(0.28), SLIDE_W - Inches(8.9) - MARGIN, Inches(0.4), right, size=11, color=MUTED, align=PP_ALIGN.RIGHT)




def footer(slide, n: int):
    add_text(slide, MARGIN, SLIDE_H - Inches(0.32), Inches(9), Inches(0.25), "W1-P3-03 화면설계서 · FMC 수집 모니터링 코파일럿 · 가상 데이터(시뮬레이터)", size=8, color=MUTED)
    add_text(slide, SLIDE_W - MARGIN - Inches(1), SLIDE_H - Inches(0.32), Inches(1), Inches(0.25), str(n), size=8, color=MUTED, align=PP_ALIGN.RIGHT)


# ── 입력 읽기 ────────────────────────────────────────────────────
def load_boxes(scr: str) -> dict:
    data = json.loads((SCREENS_DIR / f"{scr}.boxes.json").read_text(encoding="utf-8"))
    return data["boxes"]


def box_key(el: tuple) -> str:
    return el[3] if len(el) > 3 else el[2]


def check_spec_against_boxes() -> list[str]:
    """명세의 마커 위치 키가 boxes.json에 있고 화면에 보이는지 확인한다(생성 전 게이트)."""
    errors = []
    for s in SCREENS:
        boxes = load_boxes(s["id"])
        for el in s["elements"]:
            b = boxes.get(box_key(el))
            if b is None:
                errors.append(f"{s['id']}: boxes.json에 '{box_key(el)}' 없음")
            elif not b.get("visible"):
                errors.append(f"{s['id']}: '{box_key(el)}'가 캡처 화면에 보이지 않음")
    return errors


# ── 슬라이드 만들기 ──────────────────────────────────────────────
def slide_cover(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.25), SLIDE_H)
    band.fill.solid()
    band.fill.fore_color.rgb = ACCENT
    band.line.fill.background()
    add_text(s, Inches(1.0), Inches(1.8), Inches(11), Inches(0.5), "W1-P3-03", size=16, bold=True, color=ACCENT)
    add_text(s, Inches(1.0), Inches(2.35), Inches(11.5), Inches(1.0), "화면설계서 — FMC 수집 모니터링 코파일럿", size=34, bold=True)
    add_text(s, Inches(1.0), Inches(3.35), Inches(11.5), Inches(0.5), "Vue3 목업 4화면(SCR-01~04) · 구성요소 · 이벤트 · 호출 API · 관련 AC", size=16, color=MUTED)
    meta = [
        f"작성일  {date(2026, 11, 27).isoformat()}   ·   주차·단계  1주차 · P3 설계   ·   상태  검증",
        "입력  시제품 E(모니터링)·D(수집 경로 지도) · fmc_feature_spec.md(FMC-F001~F008) · W1-P3-01 아키텍처설계서 §5.3 · api/chat.yaml·fmc-data.yaml",
        "캡처  app/services/fmc-web (VITE_MOCK=true, 1440×900, 시뮬레이션 시각 2026-11-27 09:14:45) — npm run capture",
        "가상 데이터  실제 장비·회사 데이터 아님. 화면마다 '가상 데이터' 표시(FMC-F007-AC3)",
    ]
    add_text(s, Inches(1.0), Inches(4.5), Inches(11.8), Inches(1.6), meta, size=11, color=MUTED)
    return s


def slide_list(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    header_bar(s, "화면 목록", "SCR ID · 화면명 · 경로 · 주 사용자 · 관련 AC")
    rows = [[sc["id"], sc["name"], sc["path"], sc["user"], ", ".join(sc["acs"])] for sc in SCREENS]
    col_w = [1.0, 2.5, 1.9, 2.3, 4.93]
    add_table(s, MARGIN, Inches(1.15), col_w, ["SCR ID", "화면명", "경로", "주 사용자", "관련 AC"], rows, size=11, mono_cols=(2,), center_cols=(0,))
    notes = [
        "• 공통: 상단 바에 화면 탭(nav-*), 가상 데이터 표시(virtual-badge), 라인 상태(status-pill), 시뮬레이션 시각, 'API 모드'(api-mode).",
        "• 판정은 화면이 하지 않는다: 상태·원인·근거는 fmc-data 결과를 그대로 그린다(ADR-203). 목업은 src/mock/data/*.json.",
        "• 끊김 색: 청록(로고 색 #0080A8 계열) 점멸, 회색·흰색 0건(FMC-F008-AC1) — 색은 src/styles/comm.css 한 곳. 캡처 때 실제 계산 색도 검사.",
        "• 상황 4가지(정상·장비 이상·재인증·통신 끊김)는 SCR-01 한 화면의 상태다. 대표 캡처는 통신 끊김, 나머지는 보조 캡처.",
        "• 검정 번호 마커는 캡처 때 저장한 data-testid 위치(SCR-0n.boxes.json, 끊김 요소는 testid@comm)에 놓인다.",
    ]
    add_text(s, MARGIN, Inches(3.9), SLIDE_W - 2 * MARGIN, Inches(2.3), notes, size=12)
    footer(s, 2)
    return s


def place_markers(slide, img_x, img_y, scale, sc, boxes):
    """요소 상자 테두리 + 번호 원을 이미지 위에 겹친다. 원끼리 겹치면 오른쪽으로 비켜 놓는다. (리테일 그대로, 키만 box_key)"""
    d = Inches(0.26)
    placed: list[tuple[int, int]] = []
    img_w, img_h = int(VIEW_W * scale), int(VIEW_H * scale)
    for n, el in enumerate(sc["elements"], start=1):
        b = boxes[box_key(el)]
        bx, by = img_x + int(b["x"] * scale), img_y + int(b["y"] * scale)
        bw, bh = max(int(b["w"] * scale), 1), max(int(b["h"] * scale), 1)
        rect = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, bx, by, bw, bh)
        rect.fill.background()
        rect.line.color.rgb = MARKER
        rect.line.width = Pt(0.75)
        cx = min(max(bx - int(d * 0.7), img_x), img_x + img_w - d)
        cy = min(max(by - int(d * 0.7), img_y), img_y + img_h - d)
        for _ in range(12):
            if all(abs(cx - px) >= d or abs(cy - py) >= d for px, py in placed):
                break
            cx = min(cx + d + Inches(0.03), img_x + img_w - d)
        placed.append((cx, cy))
        circ = slide.shapes.add_shape(MSO_SHAPE.OVAL, cx, cy, d, d)
        circ.fill.solid()
        circ.fill.fore_color.rgb = MARKER
        circ.line.color.rgb = WHITE
        circ.line.width = Pt(1)
        tf = circ.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(n)
        r.font.size = Pt(9)
        r.font.bold = True
        r.font.color.rgb = WHITE
        r.font.name = FONT


def slide_screen(prs, sc, page_no):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    header_bar(s, f"{sc['id']}  {sc['name']}", f"경로 {sc['path']}  ·  주 사용자 {sc['user']}")
    boxes = load_boxes(sc["id"])
    img_x, img_y = MARGIN, Inches(1.0)
    pic = s.shapes.add_picture(str(SCREENS_DIR / f"{sc['id']}.png"), img_x, img_y, width=IMG_W)
    pic.line.color.rgb = RGBColor(0xCF, 0xD4, 0xDC)
    pic.line.width = Pt(0.75)
    scale = IMG_W / VIEW_W  # EMU per CSS px
    place_markers(s, img_x, img_y, scale, sc, boxes)

    tx = img_x + IMG_W + Inches(0.25)
    col_w = [0.35, 1.05, 2.43, 1.6]  # 합 5.43in
    rows = [[str(i), el[0], el[1], el[2]] for i, el in enumerate(sc["elements"], start=1)]
    size = 9 if len(rows) <= 11 else 8.5
    add_table(s, tx, Inches(1.0), col_w, ["#", "요소", "설명", "data-testid"], rows, size=size, mono_cols=(3,), center_cols=(0,))

    ty = img_y + int(VIEW_H * scale) + Inches(0.15)
    lines = ["이벤트"] + [f"• {e}" for e in sc["events"]] + ["호출 API"] + [f"• {a}" for a in sc["apis"]] + ["관련 AC  " + ", ".join(sc["acs"])]
    box = s.shapes.add_textbox(img_x, ty, IMG_W, SLIDE_H - ty - Inches(0.4))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = line
        is_head = line in ("이벤트", "호출 API") or line.startswith("관련 AC")
        r.font.size = Pt(9)
        r.font.bold = is_head
        r.font.color.rgb = ACCENT if is_head else TEXT
        r.font.name = FONT
    footer(s, page_no)
    return s


def build() -> int:
    errs = check_spec_against_boxes()
    if errs:
        print("명세 ↔ boxes.json 불일치:")
        for e in errs:
            print(f"  - {e}")
        return 1
    prs = Presentation()
    prs.slide_width, prs.slide_height = SLIDE_W, SLIDE_H
    slide_cover(prs)
    slide_list(prs)
    for i, sc in enumerate(SCREENS, start=3):
        slide_screen(prs, sc, i)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print(f"생성: {OUT} (슬라이드 {len(prs.slides)}장)")
    return 0


# ── 역검증 ───────────────────────────────────────────────────────
def grep_src(tid: str) -> bool:
    """data-testid 값이 소스에 있는지 — 문자열 리터럴('x'·"x") 또는 템플릿 리터럴(`scenario-${...}` 같은 접두)"""
    pat = re.compile(r"""['"`]""" + re.escape(tid) + r"""['"`]""")
    for f in WEB_SRC.rglob("*"):
        if f.suffix in (".vue", ".ts") and pat.search(f.read_text(encoding="utf-8")):
            return True
    return False


def shape_texts(slide) -> str:
    out = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            out.append(sh.text_frame.text)
        if sh.has_table:
            for row in sh.table.rows:
                out.extend(c.text for c in row.cells)
    return "\n".join(out)


def table_est_height(tbl, size_default=9.0) -> float:
    total = 0.0
    widths = [c.width / 914400 for c in tbl.columns]
    for row in tbl.rows:
        row_h = row.height / 914400
        for cell, w in zip(row.cells, widths):
            runs = [r for p in cell.text_frame.paragraphs for r in p.runs]
            pt = runs[0].font.size.pt if runs and runs[0].font.size else size_default
            row_h = max(row_h, est_height_in(est_lines(cell.text, w, pt), pt))
        total += row_h
    return total


def textbox_est_height(sh) -> float:
    w = sh.width / 914400
    total = 0.04
    for p in sh.text_frame.paragraphs:
        pt = p.runs[0].font.size.pt if p.runs and p.runs[0].font.size else 12
        total += est_lines(p.text, w, pt) * pt * 1.25 / 72
    return total


HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
GRAY_NAMES = re.compile(r"\b(white|gray|grey|silver|black|gainsboro|whitesmoke)\b", re.I)


def achromatic(rgb: tuple[int, int, int]) -> bool:
    return max(rgb) - min(rgb) <= 24


def comm_css_colors() -> tuple[int, list[str]]:
    """comm.css(주석 제외)의 색 값을 grep해 무채색을 찾는다."""
    text = re.sub(r"/\*.*?\*/", "", COMM_CSS.read_text(encoding="utf-8"), flags=re.S)
    vals, bad = [], []
    for m in HEX.finditer(text):
        h = m.group(1)
        h = "".join(c * 2 for c in h) if len(h) == 3 else h
        rgb = tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))
        vals.append(m.group(0))
        if achromatic(rgb):
            bad.append(m.group(0))
    bad += [m.group(0) for m in GRAY_NAMES.finditer(text)]
    return len(vals), bad


def verify() -> int:
    rows: list[tuple[str, str, str, bool]] = []
    prs = Presentation(OUT)
    W, H = prs.slide_width, prs.slide_height
    expected = 2 + len(SCREENS)
    rows.append(("전체", "슬라이드 수", f"{len(prs.slides)} (기대 {expected})", len(prs.slides) == expected))
    rows.append(("전체", "16:9", f"{W / 914400:.3f}×{H / 914400:.3f}in", abs(W / H - 16 / 9) < 0.01))

    overflow = []
    for idx, slide in enumerate(prs.slides, start=1):
        for sh in slide.shapes:
            right, bottom = sh.left + sh.width, sh.top + sh.height
            if sh.left < 0 or sh.top < 0 or right > W or bottom > H:
                overflow.append(f"{idx}:{sh.name} 경계 밖")
            if sh.has_table:
                est = table_est_height(sh.table)
                if sh.top / 914400 + est > H / 914400 - 0.3:
                    overflow.append(f"{idx}:{sh.name} 표 예상 높이 {est:.2f}in 초과")
            elif sh.has_text_frame and sh.text_frame.text.strip():
                est = textbox_est_height(sh)
                if est > sh.height / 914400 + 0.05:
                    overflow.append(f"{idx}:{sh.name} 글상자 예상 {est:.2f}in > 영역 {sh.height / 914400:.2f}in")
    rows.append(("전체", "도형 경계·글자 넘침", "없음" if not overflow else "; ".join(overflow), not overflow))

    n_css, bad_css = comm_css_colors()
    rows.append(("끊김 색", "comm.css 색 값 grep 무채색(회색·흰색·검정)", f"{n_css}개 중 {len(bad_css)}건 {bad_css}", n_css > 0 and not bad_css))

    testid_rows: list[tuple[str, str, bool, bool]] = []
    for sc, slide in zip(SCREENS, list(prs.slides)[2:]):
        txt = shape_texts(slide)
        pics = [sh for sh in slide.shapes if sh.shape_type == 13]
        tables = [sh for sh in slide.shapes if sh.has_table]
        rows.append((sc["id"], "SCR ID 텍스트", sc["id"], sc["id"] in txt))
        rows.append((sc["id"], "이미지", f"{len(pics)}개", len(pics) >= 1))
        rows.append((sc["id"], "구성요소 표", f"{len(tables)}개", len(tables) >= 1))
        ok_txt = "관련 AC" in txt and "호출 API" in txt and "이벤트" in txt
        rows.append((sc["id"], "이벤트·호출 API·관련 AC 텍스트", "있음" if ok_txt else "없음", ok_txt))
        markers = [sh for sh in slide.shapes if sh.shape_type == 1 and sh.has_text_frame and sh.text_frame.text.isdigit()]
        rows.append((sc["id"], "번호 마커 수 = 표 행 수", f"{len(markers)} / {len(sc['elements'])}", len(markers) == len(sc["elements"])))
        cc = json.loads((SCREENS_DIR / f"{sc['id']}.commcheck.json").read_text(encoding="utf-8"))
        rows.append((sc["id"], "끊김·지연 표시 실제 색 무채색", f"표시 {cc['roots']}곳·색 {cc['checked']}개 중 {len(cc['bad'])}건", not cc["bad"]))
        boxes = load_boxes(sc["id"])
        if tables:
            tbl = tables[0].table
            for el, r in zip(sc["elements"], list(tbl.rows)[1:]):
                tid = r.cells[3].text.strip()
                in_box = bool(boxes.get(box_key(el), {}).get("visible")) and tid == el[2]
                testid_rows.append((sc["id"], tid, in_box, grep_src(tid)))

    print("| 구분 | 검증 항목 | 값 | 결과 |\n|---|---|---|---|")
    for g, item, val, ok in rows:
        print(f"| {g} | {item} | {val} | {'PASS' if ok else 'FAIL'} |")
    print("\n| SCR | data-testid | boxes.json(보임) | src grep | 결과 |\n|---|---|---|---|---|")
    for scr, tid, in_box, in_src in testid_rows:
        print(f"| {scr} | `{tid}` | {'O' if in_box else 'X'} | {'O' if in_src else 'X'} | {'PASS' if in_box and in_src else 'FAIL'} |")
    fails = sum(1 for *_, ok in rows if not ok) + sum(1 for *_, a, b in testid_rows if not (a and b))
    total = len(rows) + len(testid_rows)
    print(f"\n{'PASS' if fails == 0 else 'FAIL'}: {total - fails}/{total} (testid {len(testid_rows)}개)")
    return 0 if fails == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="W1-P3-03 화면설계서 PPT 생성·검증 (FMC)")
    ap.add_argument("--verify", action="store_true", help="생성 후 PPT를 다시 읽어 검증")
    ap.add_argument("--verify-only", action="store_true", help="생성하지 않고 기존 PPT만 검증")
    args = ap.parse_args()
    if not args.verify_only:
        rc = build()
        if rc:
            return rc
    if args.verify or args.verify_only:
        return verify()
    return 0


if __name__ == "__main__":
    sys.exit(main())
