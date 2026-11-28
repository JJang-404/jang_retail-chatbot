# FMC W1-P4-01 · 한국어 BM25용 Elasticsearch 커스텀 이미지 (analysis-nori 플러그인 포함)
# 출처(J-6): 리테일 실습산출물/1주차/app/platform/data/es/Dockerfile 를 그대로 복사, 태그만 fmc/ 로 바꿈
# 기반 이미지 태그: 실습산출물/0주차/versions.lock.md (R-1)
# 빌드:  docker build --platform linux/arm64 -t fmc/elasticsearch-nori:9.5.6 app/platform/data/es
# 적재:  k3d image import (app/scripts/cluster-up.sh 가 한다)
# 색인 fmc-kb-v1 의 ko_text 분석기가 nori_tokenizer·nori_part_of_speech·nori_readingform 을 쓴다(es-index-kb.json).
FROM docker.elastic.co/elasticsearch/elasticsearch:9.5.6

# 플러그인 버전은 ES 버전과 같아야 하며, elasticsearch-plugin 이 기반 이미지 버전에 맞는 것을 받는다.
# --batch: 권한 확인 프롬프트 없이 설치
RUN bin/elasticsearch-plugin install --batch analysis-nori
