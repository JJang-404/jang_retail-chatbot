"""snippet — 질문 관련 문장, 질의 메시지 번호가 든 문장 우선, 청크 첫 부분 무조건 복사 금지."""

from retrieval_service.snippet import extract_snippet, split_sentences

CE_C2 = ("호스트는 S2F33으로 보고(RPTID)를 정의하고, S2F35로 보고를 이벤트에 연결하고, S2F37로 이벤트 보고를 켜거나 끈다. "
         "S2F33을 빈 목록으로 보내면 모든 보고와 연결이 지워지고, S2F35를 빈 목록으로 보내면 연결이 풀린다. "
         "쓸 수 있는 이벤트와 데이터는 S1F23으로 묻는다.")


def test_split_sentences():
    assert len(split_sentences(CE_C2)) == 3


def test_snippet_prefers_sentence_with_query_msg_id():
    snip = extract_snippet("S1F23은 뭘 묻나요?", CE_C2, msg_ids=["S1F23"])
    assert "S1F23으로 묻는다" in snip and not snip.startswith("호스트는")


def test_snippet_without_overlap_falls_back_to_first_sentence_and_clips():
    snip = extract_snippet("zzz", CE_C2, max_chars=20)
    assert len(snip) <= 20 and snip.endswith("…")
