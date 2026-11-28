#!/usr/bin/env bash
# =============================================================================
# FMC 로컬 실연동 기동 — 저장소 port-forward 4개 + 서비스 5개(호스트 실행)
# =============================================================================
# 근거: P4_개발/W1-P4-E2E_실연동.md §1 명령을 한 번에 묶은 것(같은 포트·같은 환경 변수).
# 전제: k3d `retail` 클러스터에 W1-P4-01 인프라(fmc-store, ai/ai-gateway)가 떠 있음,
#       각 서비스 의존성 설치됨(uv sync), Java 서비스 jar 빌드됨(./gradlew bootJar).
# 비밀: K8s Secret 값을 이 스크립트 프로세스의 환경 변수로만 읽는다 — 출력·파일 저장 없음(R-3).
# 화면: 이 스크립트가 끝나면 fmc-web 을 실제 모드로 띄운다(.claude/launch.json "fmc-web-live").
#
# 실행: bash app/scripts/dev-up.sh        (1주차 폴더에서)
# 정리: bash app/scripts/dev-down.sh
# 포트: PG 15432 · ES 19201 · Qdrant 16335 · LiteLLM 14001 · fmc-data 8082 · retrieval 8001
#       fmc-agent 8000 · chat-service 8081 · api-gateway 18080(호스트 8080 은 리테일 LB)
# =============================================================================
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"            # 1주차/app
SV="$HERE/services"
RUN="${FMC_DEV_RUN_DIR:-${TMPDIR:-/tmp}/fmc-dev}"
RUN_ID="${FMC_RUN_ID:-live}"
mkdir -p "$RUN"
: > "$RUN/pids"

start() { # start <이름> <로그> <명령...>
  local name=$1 log=$2; shift 2
  nohup "$@" >"$RUN/$log" 2>&1 &
  echo "$! $name" >>"$RUN/pids"
}
wait_http() { # wait_http <이름> <url> <초>
  local i
  for ((i = 0; i < $3; i++)); do
    if curl -s -o /dev/null -m 2 "$2"; then echo "  ✓ $1"; return 0; fi
    sleep 1
  done
  echo "  ✗ $1 — $2 응답 없음(로그 $RUN)"; return 1
}

echo "== 1. port-forward"
start pf-pg     pf-pg.log     kubectl port-forward -n fmc-store svc/postgresql    15432:5432
start pf-es     pf-es.log     kubectl port-forward -n fmc-store svc/elasticsearch 19201:9200
start pf-qdrant pf-qdrant.log kubectl port-forward -n fmc-store svc/qdrant        16335:6333
start pf-llm    pf-llm.log    kubectl port-forward -n ai        svc/ai-gateway    14001:4000
sleep 3

echo "== 2. 비밀 값(환경 변수로만)"
sec() { kubectl get secret -n fmc-app "$1" -o "jsonpath={.data.$2}" | base64 -d; }
export POSTGRES_PASSWORD; POSTGRES_PASSWORD="$(sec fmc-app-secrets POSTGRES_PASSWORD)"
export LITELLM_MASTER_KEY; LITELLM_MASTER_KEY="$(sec fmc-app-secrets LITELLM_MASTER_KEY)"
export FMC_RO_PASSWORD; FMC_RO_PASSWORD="$(sec fmc-ro FMC_RO_PASSWORD)"
FMC_PG_DSN="$(python3 -c 'import os,urllib.parse as u;print("postgresql://postgres:"+u.quote(os.environ["POSTGRES_PASSWORD"],safe="")+"@127.0.0.1:15432/fmc")')"
export FMC_PG_DSN

echo "== 3. 실시간 데이터(fmc-live) + 서비스 5개"
# W1-P3-06: 장비 8대가 15초마다 정상 웨이퍼를 보냄. 이상·끊김은 화면 시연 줄의 [주입]으로만(정상 고정 + 주입)
(cd "$SV/fmc-simulator" && FMC_LIVE_RUN_ID="$RUN_ID" \
  start fmc-live fmc-live.log uv run --frozen fmc-live --backfill-wafers 60 --host 127.0.0.1 --port 8090)
(cd "$SV/fmc-data" && FMC_CLOCK=wall FMC_RUN_ID="$RUN_ID" FMC_JUDGE_LOOP=1 FMC_LIVE_URL=http://127.0.0.1:8090 \
  start fmc-data fmc-data.log uv run --frozen uvicorn fmc_data.main:app --host 127.0.0.1 --port 8082)
(cd "$SV/retrieval-service" && ES_URL=http://127.0.0.1:19201 QDRANT_URL=http://127.0.0.1:16335 \
  AI_GATEWAY_URL=http://127.0.0.1:14001 \
  start retrieval retrieval.log uv run --frozen uvicorn retrieval_service.main:app --host 127.0.0.1 --port 8001)
(cd "$SV/fmc-agent" && AI_GATEWAY_URL=http://127.0.0.1:14001 FMC_DATA_URL=http://127.0.0.1:8082 \
  RETRIEVAL_URL=http://127.0.0.1:8001 NL2SQL_PG_HOST=127.0.0.1 NL2SQL_PG_PORT=15432 NL2SQL_PG_DB=fmc \
  start fmc-agent fmc-agent.log uv run --frozen uvicorn app.api:app --host 127.0.0.1 --port 8000)
# jar 는 실행 폴더로 복사해서 띄운다(다른 작업의 gradle clean 과 충돌 방지)
cp "$SV/chat-service/build/libs/chat-service-0.1.0.jar" "$SV/api-gateway/build/libs/api-gateway-0.1.0.jar" "$RUN/"
SERVER_PORT=8081 DB_URL=jdbc:postgresql://127.0.0.1:15432/fmc AGENT_URL=http://127.0.0.1:8000 \
  AI_GATEWAY_URL=http://127.0.0.1:14001 start chat-service chat-service.log java -jar "$RUN/chat-service-0.1.0.jar"
SERVER_PORT=18080 CHAT_SERVICE_URL=http://127.0.0.1:8081 FMC_DATA_URL=http://127.0.0.1:8082 \
  FMC_LIVE_URL=http://127.0.0.1:8090 CORS_ALLOWED_ORIGINS=http://localhost:5183,http://127.0.0.1:5183 start api-gateway api-gateway.log java -jar "$RUN/api-gateway-0.1.0.jar"

echo "== 4. 준비 확인"
ok=0
wait_http fmc-live     http://127.0.0.1:8090/healthz 60 || ok=1
wait_http fmc-data     http://127.0.0.1:8082/healthz 60 || ok=1
wait_http retrieval    http://127.0.0.1:8001/healthz 60 || ok=1
wait_http fmc-agent    http://127.0.0.1:8000/healthz 60 || ok=1
wait_http chat-service http://127.0.0.1:8081/healthz 90 || ok=1
wait_http api-gateway  http://127.0.0.1:18080/actuator/health/readiness 90 || ok=1
code=$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:18080/api/fmc/equipment || true)
echo "  게이트웨이 경유 /api/fmc/equipment → HTTP $code"
[ "$code" = 200 ] || ok=1
echo "PID 목록: $RUN/pids · 로그: $RUN/*.log"
exit $ok
