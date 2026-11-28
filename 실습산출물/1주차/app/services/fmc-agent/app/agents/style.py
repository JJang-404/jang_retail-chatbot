"""답 문체 규칙 — 현장 작업자용 개조식(W1-P3-06-H, 사용자 문체 규칙 2026-11-27).

규칙
- 개조식: 줄마다 '- ' 로 시작. 사실 + 조치만. 인사·맺음말·존댓말 꾸밈·AI 말투 금지.
- F1(수집 진단) 답 전체 ≤ 350자(S1).
- 금지 표현은 critic 이 모든 시나리오 초안에서 검사한다(걸리면 F1 = 코드 문장으로 대체, F2·F3 = 되돌림).

프롬프트 공통 문단(STYLE_RULE)을 각 워커 시스템 프롬프트 끝에 붙인다.
"""

from __future__ import annotations

import re

F1_MAX_CHARS = 350

# (패턴, 사람이 읽는 이름) — 한글은 \w 라 단어 경계 대신 앞 글자를 직접 본다
BANNED: list[tuple[re.Pattern, str]] = [
    (re.compile(r"님\s*께서|께서는|께서"), "높임 '께서'"),
    (re.compile(r"담당자님|작업자님|고객님|사용자님"), "'~님' 호칭"),
    (re.compile(r"바랍니다|부탁드립니다|드립니다|드리겠습니다|드려요|말씀"), "공손 꾸밈('바랍니다'·'드립니다'·'말씀')"),
    (re.compile(r"하시기|하십시오|하세요|해\s*주시|보시기|보세요|주시면|주십시오"), "높임 명령('하시기'·'하세요'·'주시면')"),
    (re.compile(r"안녕하세요|감사합니다|고맙습니다|죄송|양해"), "인사·사과"),
    (re.compile(r"도움이\s*(되|필요)|궁금(한|하신)|언제든(지)?|추가\s*(질문|문의)"), "맺음말"),
    (re.compile(r"(?<![가-힣])(저는|제가|저희)(?![가-힣])"), "1인칭"),
    (re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])|인공지능|언어\s*모델|챗봇으로서"), "AI 자기 언급"),
    (re.compile(r"(?<![가-힣])(물론|요약하자면|결론적으로|참고로\s*말|다시\s*말해)"), "군더더기 연결어"),
]

STYLE_RULE = """[문체 — 현장 작업자용]
- 개조식. 줄마다 '- ' 로 시작. 한 줄에 사실 하나.
- 명사형·짧은 종결(예: '끊김', '확인 필요', '정상'). 존댓말 꾸밈·인사·맺음말·사과 금지.
- '님', '께서', '바랍니다', '드립니다', '하세요', '하시기' 쓰지 않는다. '저는'·'AI' 같은 자기 언급 금지."""


def banned_phrases(text: str) -> list[str]:
    """금지 표현 목록(없으면 빈 목록). 걸린 실제 문자열과 이름을 돌려준다."""
    found: list[str] = []
    for pat, name in BANNED:
        if m := pat.search(text or ""):
            found.append(f"{name}: '{m.group(0)}'")
    return found


def non_bullet_lines(text: str) -> list[str]:
    """'- ' 로 시작하지 않는 줄(빈 줄·표 줄 제외는 호출한 쪽이 고른다)."""
    return [ln for ln in (text or "").splitlines() if ln.strip() and not ln.lstrip().startswith("- ")]


def as_bullets(text: str) -> str:
    """LLM 이 '-' 대신 '•'·'*'·'1.' 을 쓴 경우 '- ' 로 맞추고 '**' 굵게 표시를 지운다(내용은 바꾸지 않음)."""
    out = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        s = s.replace("**", "")  # 마크다운 굵게 표시 제거(채팅 화면은 일반 텍스트)
        s = re.sub(r"^(?:[•*·▪●]|\d+[.)])\s*", "- ", s)
        out.append(s)
    return "\n".join(out)
