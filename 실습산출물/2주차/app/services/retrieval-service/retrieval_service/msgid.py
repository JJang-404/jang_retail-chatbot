"""SECS-II 메시지 번호(Stream·Function, 예 S6F11) 추출·정규화 — FMC 신규 모듈.

질의 "S6F11이 뭐예요?"처럼 한국어 조사가 번호 바로 뒤에 붙으므로 ``\\b`` 를 쓰지 않는다
(파이썬 ``re`` 의 ``\\w`` 는 한글도 단어 문자라 ``S6F11이`` 사이에 단어 경계가 없다).
대신 앞뒤를 ASCII 영숫자로만 막는다:

- 앞: ASCII 영문·숫자가 아니어야 한다(``XS6F11``·``1S6F11`` 제외, ``메시지S6F11``·``(S6F11`` 허용).
- 뒤: 숫자가 아니어야 한다(``S6F111`` 을 ``S6F11`` 로 자르지 않음). 한글 조사·W 비트 표기(``S6F11W``)는 허용.
- 대소문자·사이 공백/하이픈 허용(``s6f11``·``S6 F11``·``S6-F11``), 앞자리 0 제거(``S06F011`` → ``S6F11``).
"""

from __future__ import annotations

import re

MSG_ID_RE = re.compile(r"(?<![A-Za-z0-9])[Ss]\s?0*(\d{1,3})\s?-?\s?[Ff]\s?0*(\d{1,3})(?!\d)")


def normalize(stream: str | int, function: str | int) -> str:
    return f"S{int(stream)}F{int(function)}"


def extract_msg_ids(text: str | None) -> list[str]:
    """텍스트에 나온 메시지 번호(정규화, 처음 나온 순서, 중복 제거)."""
    if not text:
        return []
    out: list[str] = []
    for s, f in MSG_ID_RE.findall(text):
        mid = normalize(s, f)
        if mid not in out:
            out.append(mid)
    return out


def normalize_list(values: list[str] | None) -> list[str]:
    """요청·시드의 메시지 번호 목록 정규화(형식이 아닌 값은 버림)."""
    out: list[str] = []
    for v in values or []:
        for mid in extract_msg_ids(str(v)):
            if mid not in out:
                out.append(mid)
    return out
