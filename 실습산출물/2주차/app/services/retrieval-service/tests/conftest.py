"""공용 픽스처. 실연동 테스트(@pytest.mark.live)는 RUN_LIVE=1 일 때만 실행한다(기본 skip, 네트워크 없음)."""

import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.getenv("RUN_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="실연동 테스트: RUN_LIVE=1 일 때만 실행")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
