"""메시지 단위 청킹 — 시드 레코드 단위, 긴 본문은 메시지 번호가 바뀌는 문장에서 나눔, 출처 3항목 거절, 멱등 ID."""

import uuid
from pathlib import Path

from retrieval_service.chunking import Chunk, build_chunks, chunk_point_id, chunk_record, load_seed, split_by_message
from retrieval_service.config import Settings

BASE = {
    "doc_id": "PUB-X", "title": "GEM 테스트 문서", "doc_type": "protocol_public", "tags": ["t"],
    "source_url": "https://example.org/x", "accessed_at": "2026-11-27", "license": "CC BY-SA 4.0",
    "redistribution": "가능", "url_verified": True, "verify_note": "", "is_lecture_material": False,
}


def rec(**kw):
    return {**BASE, **kw}


def test_short_record_is_one_chunk_with_seed_id_and_union_msg_ids():
    r = rec(chunk_id="PUB-X#c1", section="S6F11 이벤트 보고", msg_id=["s6f11"],
            body="이벤트 보고가 오지 않으면 S1F13 성공 여부를 본다.")
    [c] = chunk_record(r, max_chars=600)
    assert c.chunk_id == "PUB-X#c1"
    assert c.msg_id == ("S6F11", "S1F13")  # 시드(정규화) + 본문에서 뽑은 번호
    assert c.body == r["body"]
    assert "S6F11 이벤트 보고" in c.embed_text  # 절 제목도 임베딩 입력에


def test_long_body_splits_where_message_changes_not_by_paragraph():
    body = ("호스트는 S2F33으로 보고를 정의한다. 빈 목록이면 모두 지운다. "
            "S2F35로 보고를 이벤트에 연결한다. 연결을 바꾸려면 먼저 푼다. "
            "S2F37로 이벤트 보고를 켜거나 끈다.")
    parts = split_by_message(body, max_chars=60)
    assert parts == [
        "호스트는 S2F33으로 보고를 정의한다. 빈 목록이면 모두 지운다.",
        "S2F35로 보고를 이벤트에 연결한다. 연결을 바꾸려면 먼저 푼다.",
        "S2F37로 이벤트 보고를 켜거나 끈다.",
    ]
    chunks = chunk_record(rec(chunk_id="PUB-X#c2", section="보고 정의", msg_id=["S2F33", "S2F35", "S2F37"], body=body),
                          max_chars=60)
    assert [c.chunk_id for c in chunks] == ["PUB-X#c2.m1", "PUB-X#c2.m2", "PUB-X#c2.m3"]
    assert [c.msg_id for c in chunks] == [("S2F33",), ("S2F35",), ("S2F37",)]


def test_sentence_without_message_stays_with_previous_message():
    parts = split_by_message("S1F3로 묻는다. 목록을 비우면 전부 온다. S1F11로 이름을 묻는다.", max_chars=10)
    # 길이 초과로 나뉘더라도 번호 없는 문장이 다음 메시지 묶음 앞에 붙지 않는다
    assert parts[0].startswith("S1F3") and parts[-1].startswith("S1F11")


def test_missing_source_or_lecture_material_is_rejected():
    ok = rec(chunk_id="A#c1", doc_id="A", section="s", msg_id=[], body="본문.")
    no_url = rec(chunk_id="B#c1", doc_id="B", section="s", msg_id=[], body="본문.", source_url="")
    lecture = rec(chunk_id="C#c1", doc_id="C", section="s", msg_id=[], body="본문.", is_lecture_material=True)
    chunks, rejected = build_chunks([ok, no_url, lecture])
    assert [c.doc_id for c in chunks] == ["A"] and rejected == ["B", "C"]


def test_point_id_is_deterministic_uuid5():
    assert chunk_point_id("PUB-PDF-CE#c3") == str(uuid.uuid5(uuid.NAMESPACE_URL, "PUB-PDF-CE#c3"))
    assert chunk_point_id("PUB-PDF-CE#c3") == chunk_point_id("PUB-PDF-CE#c3")


def test_es_source_matches_index_mapping_fields():
    mapping = {"chunk_id", "doc_id", "title", "section", "body", "msg_id", "source_url", "accessed_at", "license",
               "redistribution", "url_verified", "verify_note", "is_lecture_material", "doc_type", "tags"}
    [c] = chunk_record(rec(chunk_id="A#c1", section="s", msg_id=[], body="b."))
    assert set(c.es_source()) == mapping  # es-index-kb.json dynamic=strict 매핑과 같은 필드
    assert c.qdrant_payload()["accessed_at"] == "2026-11-27T00:00:00Z"


def test_real_seed_corpus():
    s = Settings()
    assert Path(s.seed_dir).is_dir(), s.seed_dir
    records = load_seed(s.seed_dir, s.seed_file)
    chunks, rejected = build_chunks(records, s.chunk_max_chars)
    assert isinstance(chunks[0], Chunk)
    assert len(chunks) == 27 and rejected == []  # W1-P3-02 시드: 27청크·16문서·출처 결측 0
    by_id = {c.chunk_id: c for c in chunks}
    assert by_id["PUB-PDF-CE#c3"].msg_id == ("S6F11",)
    assert "S1F13" in by_id["PUB-PDF-E5#c1"].msg_id  # 시드 msg_id 엔 없지만 본문 예시에 나온 번호
    # 다시 만들어도 같은 ID(멱등)
    assert [c.chunk_id for c in build_chunks(records, s.chunk_max_chars)[0]] == [c.chunk_id for c in chunks]
