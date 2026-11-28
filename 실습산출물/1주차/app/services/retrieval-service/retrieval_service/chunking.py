"""시드 → 검색 청크 변환 (메시지 단위 청킹).

출처(J-6): 리테일 ``retrieval_service/chunking.py`` 의 Chunk·UUIDv5·중복 검사 구조를 복사한 뒤, 리테일 원천(정책 조항·FAQ·
상품·가이드) 청커를 지우고 FMC 공개 프로토콜 코퍼스(``app/data/seed/protocol_corpus.json``, W1-P3-02) 청커로 바꿨다.

청킹 규칙 — **메시지 단위**(문단·고정 길이 아님)
1. 시드 레코드 1개(문서 ``doc_id`` 의 절 ``section``)가 기본 단위다. 코퍼스는 절마다 한 메시지(또는 한 묶음의 메시지
   거래)를 설명하도록 이미 나뉘어 있다(예: ``PUB-PDF-CE#c3`` = S6F11).
2. 본문이 ``max_chars`` 를 넘으면 문장으로 나눈 뒤, **문장이 처음 언급하는 메시지 번호가 바뀌는 곳**에서 자른다.
   메시지 번호가 없는 문장은 앞 문장 묶음에 붙는다(설명이 메시지 정의와 떨어지지 않게). 나눈 조각은
   ``<chunk_id>.m<n>`` (n=1부터)이다. 나누지 않으면 시드 chunk_id 를 그대로 쓴다.
3. 청크의 메시지 번호 ``msg_id`` = 시드 ``msg_id`` ∪ 제목·절·본문에서 뽑은 번호(정규화, 대문자). 나눈 조각은
   시드 목록 중 그 조각에 실제로 나온 번호 + 조각에서 뽑은 번호만 갖는다.
4. 출처 3항목(``source_url``·``accessed_at``·``license``)이 비었거나 ``is_lecture_material`` 이 참인 문서는 넣지 않고
   ``rejected`` 에 doc_id 를 남긴다(FMC-F005-AC3, 강의 자료 0건).

같은 chunk_id 를 ES ``_id`` 와 Qdrant 포인트 ID(UUIDv5)에 함께 쓰므로 재적재가 멱등이다.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .msgid import extract_msg_ids, normalize_list

# Qdrant 포인트 ID 네임스페이스: uuid5(NAMESPACE_URL, chunk_id). 바꾸면 기존 포인트와 ID가 달라지므로 고정.
CHUNK_UUID_NAMESPACE = uuid.NAMESPACE_URL

_SENT_SPLIT_RE = re.compile(r"(?<=[.?!])\s+")
REQUIRED_SOURCE_FIELDS = ("source_url", "accessed_at", "license")


@dataclass(frozen=True)
class Chunk:
    """ES 문서·Qdrant 포인트 하나에 대응하는 청크(필드 이름은 app/platform/data/es-index-kb.json 매핑과 같음)."""

    chunk_id: str
    doc_id: str
    title: str
    section: str
    doc_type: str
    body: str
    msg_id: tuple[str, ...]
    source_url: str
    accessed_at: str  # YYYY-MM-DD
    license: str
    redistribution: str = ""
    url_verified: bool = False
    verify_note: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def point_id(self) -> str:
        return chunk_point_id(self.chunk_id)

    @property
    def embed_text(self) -> str:
        """임베딩 입력: 제목·절·본문(메시지 번호가 절 제목에만 있는 경우도 벡터에 담기게)."""
        return f"{self.title} — {self.section}\n{self.body}"

    def es_source(self) -> dict:
        """ES fmc-kb-v1 매핑(dynamic=strict)에 맞춘 문서 본문."""
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "body": self.body,
            "msg_id": list(self.msg_id),
            "source_url": self.source_url,
            "accessed_at": self.accessed_at,
            "license": self.license,
            "redistribution": self.redistribution,
            "url_verified": self.url_verified,
            "verify_note": self.verify_note,
            "is_lecture_material": False,
            "doc_type": self.doc_type,
            "tags": list(self.tags),
        }

    def qdrant_payload(self) -> dict:
        """Qdrant payload. accessed_at 은 datetime 인덱스라 RFC 3339 로 넣는다(qdrant-kb.json _comment)."""
        p = self.es_source()
        p["accessed_at"] = f"{self.accessed_at}T00:00:00Z"
        return p


def chunk_point_id(chunk_id: str) -> str:
    """chunk_id → Qdrant 포인트 ID(UUIDv5 문자열). 같은 입력이면 항상 같은 값."""
    return str(uuid.uuid5(CHUNK_UUID_NAMESPACE, chunk_id))


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT_RE.split(text.strip()) if s.strip()]


def split_by_message(body: str, max_chars: int) -> list[str]:
    """본문을 메시지 단위 조각으로 나눈다. 짧으면 [본문] 그대로.

    문장이 처음 언급하는 메시지 번호가 지금 묶음의 대표 번호와 다르면 새 조각을 연다. 메시지 번호가 없는 문장은
    지금 묶음에 붙인다. 묶음이 max_chars 를 넘으면 번호가 같아도 연다(한 문장이 길면 그 문장 하나가 한 조각).
    """
    text = body.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    groups: list[list[str]] = []
    lead: str | None = None
    for sent in split_sentences(text):
        ids = extract_msg_ids(sent)
        first = ids[0] if ids else None
        cur_len = sum(len(s) + 1 for s in groups[-1]) if groups else 0
        new_msg = first is not None and lead is not None and first != lead
        if not groups or new_msg or cur_len + len(sent) > max_chars:
            groups.append([sent])
            lead = first
        else:
            groups[-1].append(sent)
            if lead is None:
                lead = first
    return [" ".join(g) for g in groups]


def _missing_source(rec: dict) -> bool:
    return any(not str(rec.get(k) or "").strip() for k in REQUIRED_SOURCE_FIELDS)


def chunk_record(rec: dict, max_chars: int = 600) -> list[Chunk]:
    """시드 레코드 1개 → 청크 1개 이상."""
    base_id = rec.get("chunk_id") or f"{rec['doc_id']}#c1"
    pieces = split_by_message(rec.get("body", ""), max_chars)
    seed_ids = normalize_list(rec.get("msg_id"))
    head_ids = extract_msg_ids(f"{rec.get('title', '')} {rec.get('section', '')}")
    out: list[Chunk] = []
    for n, piece in enumerate(pieces, start=1):
        body_ids = extract_msg_ids(piece)
        if len(pieces) == 1:
            ids = seed_ids + [m for m in head_ids + body_ids if m not in seed_ids]
        else:
            ids = [m for m in seed_ids if m in body_ids] + [m for m in body_ids if m not in seed_ids]
            if n == 1:
                ids += [m for m in head_ids if m not in ids]
        out.append(
            Chunk(
                chunk_id=base_id if len(pieces) == 1 else f"{base_id}.m{n}",
                doc_id=rec["doc_id"],
                title=rec.get("title", ""),
                section=rec.get("section", "") or "",
                doc_type=rec.get("doc_type", "protocol_public"),
                body=piece,
                msg_id=tuple(ids),
                source_url=rec["source_url"],
                accessed_at=str(rec["accessed_at"])[:10],
                license=rec["license"],
                redistribution=rec.get("redistribution", "") or "",
                url_verified=bool(rec.get("url_verified", False)),
                verify_note=rec.get("verify_note", "") or "",
                tags=tuple(rec.get("tags", []) or []),
            )
        )
    return out


def build_chunks(records: list[dict], max_chars: int = 600) -> tuple[list[Chunk], list[str]]:
    """시드 전체 → (청크 목록, 넣지 않은 doc_id 목록). chunk_id 중복이면 ValueError."""
    chunks: list[Chunk] = []
    rejected: list[str] = []
    for rec in records:
        if rec.get("is_lecture_material") or _missing_source(rec):
            if rec.get("doc_id") not in rejected:
                rejected.append(rec.get("doc_id", "?"))
            continue
        chunks.extend(chunk_record(rec, max_chars))
    ids = [c.chunk_id for c in chunks]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError(f"chunk_id 중복: {dup}")
    return chunks, rejected


def load_seed(seed_dir: str | Path, seed_file: str = "protocol_corpus.json") -> list[dict]:
    """프로토콜 코퍼스 시드(JSON 배열)를 읽는다."""
    with open(Path(seed_dir) / seed_file, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError(f"{seed_file}: JSON 배열이 아님")
    return data
