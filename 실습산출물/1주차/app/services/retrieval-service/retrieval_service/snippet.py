"""질문 관련 문장(snippet) 추출.

출처(J-6): 리테일 ``retrieval_service/snippet.py`` 를 복사한 뒤 수정 — 질의의 메시지 번호(S6F11 등)가 든 문장에
가산점(+3)을 더했다(``msg_ids`` 인자). 나머지 규칙은 리테일과 같다.

AGENTS.md 규칙: 인용 요약은 청크의 **첫 부분을 무조건 복사하지 않는다**. 질문에 답하는 문장·값이
인용 텍스트에 드러나야 한다. 그래서 청크를 문장으로 나눈 뒤 질문과의 겹침으로 점수를 매겨 고른다.

단계
1. 문장 분리: 줄바꿈과 문장 끝(. ? !) 기준. 출처 머리글 줄(``[교환 정책] 제1조 …``, ``[상품] …``)과
   FAQ 질문 줄(``Q. …``)은 **후보에서 뺀다** — 질문을 되풀이할 뿐 답이 아니기 때문.
2. 점수: 질의 어절별 문자 2-gram 이 문장에 몇 개 겹치는지(한국어 조사 변화 '교환은/교환을'에 강함).
   질의가 수치를 묻는 경우(얼마·며칠·기간·요금·가격·'5만 원'·무게 …) 숫자가 든 문장에 가산점.
   ('배송비'는 제외 — "배송비는 누가 내나요?"처럼 금액이 아니라 부담 주체를 묻는 경우가 많다)
3. 최고 점수 문장 + (가까운 점수의) 두 번째 문장을 원문 순서로 이어 ``max_chars`` 이내로 돌려준다.
   수치를 묻는 질의인데 고른 문장에 숫자가 없으면, 숫자가 든 문장 중 최고 점수 문장을 하나 더 넣는다
   (예: S1 "5만 원 이하 린넨 셔츠" → 설명 문장 + '가격 39,000원' 문장).
   겹침이 하나도 없으면 첫 '본문' 문장(머리글 제외)을 돌려준다.

이 모듈은 네트워크·형태소 분석기 없이 동작한다(단위 테스트 대상).
"""

from __future__ import annotations

import re

from .msgid import extract_msg_ids

_WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")
_SENT_SPLIT_RE = re.compile(r"(?<=[.?!])\s+")
_NUMERIC_INTENT_RE = re.compile(
    r"얼마|며칠|몇|기간|기한|요금|비용|금액|언제|까지|시간|할인율|퍼센트|%|가격|\d\s*만?\s*원|원대|이하|이상|무게|가벼|무거|저렴|길이|글자"
)
_HAS_NUMBER_RE = re.compile(r"\d")


def _is_header(line: str) -> bool:
    s = line.lstrip()
    return s.startswith("[") or s.startswith("Q.") or s.startswith("#")


def split_sentences(text: str) -> list[str]:
    """본문 문장 목록(머리글·FAQ 질문 줄 제외). 'A. ' 접두는 떼어 낸다."""
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or _is_header(line):
            continue
        if line.startswith("A."):
            line = line[2:].strip()
        if line.startswith("- "):
            line = line[2:].strip()
        out.extend(s.strip() for s in _SENT_SPLIT_RE.split(line) if s.strip())
    return out


def _bigrams(text: str) -> set[str]:
    grams: set[str] = set()
    for w in _WORD_RE.findall(text.lower()):
        if len(w) == 1:
            grams.add(w)
        grams.update(w[i : i + 2] for i in range(len(w) - 1))
    return grams


MSG_BONUS = 3.0


def score_sentence(query: str, sentence: str, msg_ids: list[str] | None = None) -> float:
    q = _bigrams(query)
    s = _bigrams(sentence)
    score = float(len(q & s))
    if msg_ids:
        found = set(extract_msg_ids(sentence))
        score += MSG_BONUS * sum(1 for m in msg_ids if m in found)
    if _NUMERIC_INTENT_RE.search(query) and _HAS_NUMBER_RE.search(sentence):
        score += 1.5
    return score


def extract_snippet(query: str, text: str, max_chars: int = 240, msg_ids: list[str] | None = None) -> str:
    """질문 관련 문장 1~2개를 원문 순서로 돌려준다. msg_ids 가 든 문장을 우선한다."""
    sents = split_sentences(text)
    if not sents:
        return text.strip()[:max_chars]
    scored = [(score_sentence(query, s, msg_ids), i, s) for i, s in enumerate(sents)]
    best = max(scored, key=lambda t: (t[0], -t[1]))
    if best[0] <= 0:
        return _clip(sents[0], max_chars)
    chosen = [best]
    rest = sorted((t for t in scored if t[1] != best[1]), key=lambda t: (-t[0], t[1]))
    numeric = bool(_NUMERIC_INTENT_RE.search(query))
    if numeric and not _HAS_NUMBER_RE.search(best[2]):
        digit = [t for t in rest if _HAS_NUMBER_RE.search(t[2]) and t[0] > 0]
        if digit:
            chosen.append(digit[0])
    if len(chosen) == 1 and rest:
        second = rest[0]
        if second[0] >= max(1.0, 0.6 * best[0]) and len(best[2]) + len(second[2]) + 1 <= max_chars:
            chosen.append(second)
    chosen.sort(key=lambda t: t[1])
    return _clip(" ".join(t[2] for t in chosen), max_chars)


def _clip(s: str, max_chars: int) -> str:
    return s if len(s) <= max_chars else s[: max_chars - 1].rstrip() + "…"
