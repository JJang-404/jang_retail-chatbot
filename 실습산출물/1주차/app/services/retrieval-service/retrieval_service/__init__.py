"""retrieval-service (FMC W1-P4-03).

공개 프로토콜 문서(SECS/GEM 등) Hybrid RAG(Elasticsearch BM25·nori+표준 분석기 + Qdrant 벡터 + RRF)를 fmc-agent 에
HTTP(포트 8001)로 제공한다. 계약 정본: ``P3_설계/api/retrieval.yaml``. 출처(J-6): 리테일 1주차 retrieval-service 복사 후
그래프 검색을 지우고 FMC 코퍼스·메시지 번호 처리로 바꿨다.

모듈 구성
- ``config``     : 환경 변수 설정
- ``msgid``      : 메시지 번호(S6F11 등) 추출·정규화
- ``chunking``   : 시드 → 메시지 단위 청크, chunk_id·UUIDv5, 출처 3항목 거절
- ``fusion``     : RRF 결합
- ``snippet``    : 질문 관련 문장 추출(청크 첫 부분 복사 금지, 메시지 번호 문장 우선)
- ``gate``       : 근거 게이트 지원 필드(top 코사인·메시지 번호 상위 5개 포함 여부)
- ``backends``   : ES·Qdrant·임베딩 클라이언트 래퍼
- ``service``    : 검색·적재 흐름
- ``main``       : FastAPI 앱(엔드포인트·구조화 로그·오류 형식)
"""

__version__ = "0.1.0"
