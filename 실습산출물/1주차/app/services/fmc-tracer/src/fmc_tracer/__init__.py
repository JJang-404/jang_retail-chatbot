"""FMC 트레이서 불릿.

시뮬레이터 출력(계약 v0.1 JSONL) → PostgreSQL Bronze 적재(멱등) → 구간별 상태 판정 → 끊김 구간 진단
→ 알림 → 수집 경로 지도(status.json)까지 한 번에 잇는 가장 얇은 끝-끝 경로.
"""

__version__ = "0.1.0"
