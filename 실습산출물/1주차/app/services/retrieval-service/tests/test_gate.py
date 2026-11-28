"""근거 게이트 지원 필드 — top 코사인 임계 + 질의 메시지 번호가 상위 k(5)개에 있는지."""

from retrieval_service.gate import decide


def test_pass_when_cosine_above_and_msg_in_top():
    g = decide(0.71, 0.60, ["S6F11"], [["S6F11"], [], ["S1F3"]])
    assert g.passed and g.reasons == [] and g.msg_in_top5 is True and g.missing_message_ids == []


def test_fail_below_threshold():
    g = decide(0.5999, 0.60, [], [[]])
    assert not g.passed and "top_cosine" in g.reasons[0] and g.msg_in_top5 is None


def test_boundary_equal_passes():
    assert decide(0.60, 0.60).passed


def test_fail_when_query_msg_missing_even_with_high_cosine():
    g = decide(0.80, 0.60, ["S6F11", "S9F9"], [["S6F11"]])
    assert not g.passed and g.missing_message_ids == ["S9F9"] and g.msg_in_top5 is False


def test_msg_in_top5_only_counts_first_five_hits():
    hits = [[], [], [], [], [], ["S6F11"]]  # 6번째에만 있음(k=6 요청)
    g = decide(0.75, 0.60, ["S6F11"], hits)
    assert g.missing_message_ids == [] and g.msg_in_top5 is False


def test_no_hits_fails():
    g = decide(None, 0.60, ["S6F11"], [])
    assert not g.passed and g.reasons[0] == "no_hits" and g.as_dict()["top_cosine"] == 0.0
