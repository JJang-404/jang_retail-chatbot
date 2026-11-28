"""메시지 번호 추출 — 한국어 조사가 바로 붙어도(\\b 없이) 뽑고, 정규화한다."""

import pytest

from retrieval_service.msgid import extract_msg_ids, normalize_list


@pytest.mark.parametrize(
    "text, expected",
    [
        ("S6F11이 뭐예요?", ["S6F11"]),          # 조사 '이'가 바로 붙음 — \b 로는 못 뽑는 경우
        ("S6F11은 이벤트 보고", ["S6F11"]),
        ("s6f11를 안 보내요", ["S6F11"]),        # 소문자
        ("S06F011 형식", ["S6F11"]),             # 앞자리 0
        ("S6 F11, S6-F11", ["S6F11"]),           # 공백·하이픈, 중복 제거
        ("S1F13/S1F14 성공", ["S1F13", "S1F14"]),
        ("메시지S2F23으로 정의", ["S2F23"]),      # 앞에 한글
        ("(S5F1)", ["S5F1"]),
        ("S6F11W 응답 필요", ["S6F11"]),          # W 비트 표기
        ("S2F33과 S2F35의 차이", ["S2F33", "S2F35"]),
    ],
)
def test_extracts_with_korean_particles(text, expected):
    assert extract_msg_ids(text) == expected


@pytest.mark.parametrize("text", ["SECS/GEM 개요", "XS6F11", "1S6F11", "S6F", "SF11", "", None, "E37 HSMS"])
def test_rejects_non_message_tokens(text):
    assert extract_msg_ids(text) == []


def test_s6f111_is_not_truncated_to_s6f11():
    assert extract_msg_ids("S6F111") == ["S6F111"]


def test_normalize_list_drops_invalid():
    assert normalize_list(["s6f11", "S06F01", "bad", "S6F11"]) == ["S6F11", "S6F1"]
