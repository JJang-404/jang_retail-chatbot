"""근거 게이트 지원 필드 계산 (계약 ``P3_설계/api/retrieval.yaml`` GateDetail, 정본 FMC-F005-AC2).

출처(J-6): 리테일 ``retrieval_service/gate.py`` 의 GateResult·decide 구조를 복사한 뒤 수정 — 리테일 어휘 게이트(nori
미등록 명사)를 지우고 FMC 기준 **메시지 번호 게이트**로 바꿨다.

판정 재료
1. ``top_score`` = 반환한 hit 중 최고 벡터 코사인(RRF 점수는 순위만으로 만든 값이라 절대 척도가 아님).
2. ``query_message_ids`` = 질의에서 뽑은 메시지 번호(``msgid.extract_msg_ids``).
3. ``missing_message_ids`` = 그중 반환한 상위 k개 청크의 ``msg_id`` 어디에도 없는 번호.
4. ``msg_in_top5`` = 질의 번호가 모두 상위 5개 청크에 있는지(질의에 번호가 없으면 null).

``threshold_passed`` = top_score ≥ threshold AND missing_message_ids 가 비었음. 이 값은 참고용이고, 임계 0.6 최종 판정은
fmc-agent faq 노드가 한다(W1-P4-03 프롬프트 [요청] 3). 순수 함수만 둔다(단위 테스트 대상).
"""

from __future__ import annotations

from dataclasses import dataclass, field

CRITERION = "top_cosine>=threshold AND message_ids_in_top_k"


@dataclass(frozen=True)
class GateResult:
    passed: bool
    top_score: float
    threshold: float
    query_message_ids: list[str] = field(default_factory=list)
    missing_message_ids: list[str] = field(default_factory=list)
    msg_in_top5: bool | None = None
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "criterion": CRITERION,
            "top_cosine": round(self.top_score, 4),
            "query_message_ids": self.query_message_ids,
            "missing_message_ids": self.missing_message_ids,
            "msg_in_top5": self.msg_in_top5,
            "reasons": self.reasons,
        }


def msg_ids_covered(query_ids: list[str], hit_msg_ids: list[list[str]]) -> list[str]:
    """질의 번호 중 hit 들의 msg_id 어디에도 없는 것(순서 유지)."""
    have = {m for ids in hit_msg_ids for m in ids}
    return [m for m in query_ids if m not in have]


def decide(top_cosine: float | None, threshold: float, query_ids: list[str] | None = None,
           hit_msg_ids: list[list[str]] | None = None) -> GateResult:
    """hit 이 없으면(top_cosine=None) 항상 실패. hit_msg_ids 는 순위 순서(앞 5개로 msg_in_top5 계산)."""
    query_ids = list(query_ids or [])
    hit_msg_ids = list(hit_msg_ids or [])
    reasons: list[str] = []
    score = float(top_cosine) if top_cosine is not None else 0.0
    if top_cosine is None:
        reasons.append("no_hits")
    elif score < threshold:
        reasons.append(f"top_cosine {score:.4f} < threshold {threshold:.4f}")
    missing = msg_ids_covered(query_ids, hit_msg_ids)
    if missing:
        reasons.append("message_ids_not_in_top_k: " + ", ".join(missing))
    in_top5 = None if not query_ids else not msg_ids_covered(query_ids, hit_msg_ids[:5])
    return GateResult(
        passed=not reasons,
        top_score=score,
        threshold=threshold,
        query_message_ids=query_ids,
        missing_message_ids=missing,
        msg_in_top5=in_top5,
        reasons=reasons,
    )
