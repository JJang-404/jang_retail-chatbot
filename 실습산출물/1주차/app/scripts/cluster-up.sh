#!/usr/bin/env bash
# =====================================================================
# FMC W1-P4-01 · k3d 클러스터 재사용 + FMC 데이터 인프라 기동 (멱등 — 여러 번 실행해도 결과가 같다)
# 출처(J-6): 리테일 실습산출물/1주차/app/scripts/cluster-up.sh 복사 후 수정. 원본 과제는 .ps1(Windows) → macOS bash.
#   바꾼 것: 네임스페이스 app·data·ai → fmc-app·fmc-store(ADR-004), Neo4j 줄 제거, 리테일 ai-gateway 공유 판정 추가,
#            FMC 이미지 3개(ES nori·fmc-simulator·fmc-tracer) 빌드·적재, 노드 이미지 비교를 태그 → 태그+레이어 목록으로.
#   리테일 네임스페이스(app·data·ai)의 리소스는 만들거나 바꾸지 않는다(읽기만: ai-gateway 상태·/v1/models).
#
# 단계
#   1) 클러스터 retail 이 있으면 재사용, 없을 때만 생성(포트 8080:80@loadbalancer, k3s 이미지는 versions.lock)
#   2) 이미지: FMC 빌드 이미지 3개(linux/arm64) + 레지스트리 이미지 → 노드에 없거나 다를 때만 k3d image import
#   3) 네임스페이스 fmc-app·fmc-store
#   4) Secret: .env 에서 필요한 키만 임시 env 파일로 → kubectl create secret --from-env-file (값은 출력하지 않음, R-3)
#   5) AI 게이트웨이: 리테일 ai/ai-gateway 가 별칭 3개(chat-small·chat-large·embed)를 주면 공유(ADR-004),
#      아니면(또는 FMC_AI_GATEWAY=fmc) FMC 전용 게이트웨이(fmc-ai, platform/k8s/fallback/ai-gateway)를 띄운다.
#      고른 주소를 ConfigMap fmc-app/fmc-ai-endpoint(AI_GATEWAY_URL)에 남긴다 — 서비스들이 이 값을 읽는다.
#   6) kubectl apply -k platform/k8s/base → rollout status·kubectl wait 로 Ready 대기
#
# 실행 (1주차 산출물 루트 jang_retail-chatbot/실습산출물/1주차 에서):  bash app/scripts/cluster-up.sh
# 다음: bash app/scripts/apply-schemas.sh → bash app/scripts/verify-infra.sh
# =====================================================================
set -euo pipefail
trap 'echo "오류: 줄 $LINENO 에서 실패: $BASH_COMMAND" >&2' ERR

CLUSTER="retail"
K3S_IMAGE="rancher/k3s:v1.36.4-k3s1"
ES_IMAGE="fmc/elasticsearch-nori:9.5.6"
SIM_IMAGE="fmc/fmc-simulator:0.1.0"
TRACER_IMAGE="fmc/fmc-tracer:0.1.0"
REGISTRY_IMAGES=(postgres:18.7 qdrant/qdrant:v1.20.1)
LITELLM_IMAGE="ghcr.io/berriai/litellm:v1.109.1"          # FMC 전용 게이트웨이를 띄울 때만 적재
AI_MODE="${FMC_AI_GATEWAY:-auto}"                          # auto | shared | fmc

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"                 # …/jang_retail-chatbot/실습산출물/1주차/app
REPO_ROOT="$(cd "$APP_DIR/../../../.." && pwd)"             # 저장소 루트(.env 위치)
ENV_FILE="$REPO_ROOT/.env"
TMPD="$(mktemp -d)"
PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; rm -rf "$TMPD"; }
trap cleanup EXIT
log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

[[ -f "$ENV_FILE" ]] || { echo "오류: $ENV_FILE 없음 (0주차 W0-09)"; exit 1; }

# ---------- 1) 클러스터 ----------
if k3d cluster list -o json | python3 -c "import json,sys; sys.exit(0 if any(c['name']=='$CLUSTER' for c in json.load(sys.stdin)) else 1)"; then
  log "클러스터 $CLUSTER 이미 있음 — 재사용"
  k3d cluster start "$CLUSTER" >/dev/null 2>&1 || true
else
  log "클러스터 $CLUSTER 생성"
  k3d cluster create "$CLUSTER" --image "$K3S_IMAGE" --agents 1 -p "8080:80@loadbalancer" --wait
fi
kubectl config use-context "k3d-$CLUSTER" >/dev/null
kubectl wait --for=condition=Ready node --all --timeout=120s >/dev/null

# ---------- 2) 이미지 ----------
# 노드(containerd)에 이미지가 있는지 — 모든 노드에서 태그가 일치해야 true.
# 레이어 목록(diff_ids)을 주면 그것까지 같아야 true. 이미지 ID 로 비교하지 않는 이유: Docker(containerd 저장소)의 Id 는
# 매 빌드마다 바뀌는 인덱스 digest(빌드 증명 첨부)이고 crictl 의 id 는 config digest 라 서로 비교할 수 없다(W1-P4-01 2회차 실측).
# (crictl images -q <ref> 는 일치하는 것이 없으면 전체 목록을 내므로 쓰지 않는다 — 리테일 W1-P4-01 1회차 결함)
node_has() {   # node_has <ref> [layers-json]
  local want="$1" layers="${2:-}" n
  [[ "$want" == */*/* || "$want" == *.*/* ]] || want="docker.io/$( [[ "$want" == */* ]] && echo "$want" || echo "library/$want")"
  local nodes; nodes="$(docker ps --format '{{.Names}}' | grep -E "^k3d-$CLUSTER-(server|agent)-[0-9]+$")"
  [[ -n "$nodes" ]] || { echo "오류: 클러스터 노드를 찾지 못함" >&2; exit 1; }
  for n in $nodes; do
    docker exec "$n" crictl images -o json 2>/dev/null | python3 -c "
import json,sys
sys.exit(0 if any(sys.argv[1] in i.get('repoTags',[]) for i in json.load(sys.stdin)['images']) else 1)" "$want" || return 1
    if [[ -n "$layers" ]]; then
      docker exec "$n" crictl inspecti -o json "$want" 2>/dev/null | python3 -c "
import json,sys
sys.exit(0 if json.load(sys.stdin)['info']['imageSpec']['rootfs']['diff_ids']==json.loads(sys.argv[1]) else 1)" "$layers" || return 1
    fi
  done
}
import_checked() {   # k3d 는 노드별 실패에도 "Successfully imported" 를 출력하므로 ERRO 줄을 직접 검사(0주차 W0-05)
  local out; out="$(k3d image import "$@" -c "$CLUSTER" 2>&1)"
  if grep -q "ERRO" <<<"$out"; then echo "$out" | grep ERRO; return 1; fi
}
build_and_import() {   # build_and_import <tag> <context>  — 빌드는 캐시로 빠르다. 노드 레이어가 다를 때만 적재
  local tag="$1" ctx="$2" layers
  docker build --platform linux/arm64 -q -t "$tag" "$ctx" >/dev/null
  layers="$(docker image inspect --platform linux/arm64 -f '{{json .RootFS.Layers}}' "$tag")"
  if node_has "$tag" "$layers"; then log "$tag 노드에 같은 이미지(레이어 일치) 있음"; return 0; fi
  log "$tag 적재"
  docker save --platform linux/arm64 "$tag" -o "$TMPD/img.tar"
  import_checked "$TMPD/img.tar"; rm -f "$TMPD/img.tar"
}
pull_and_import() {
  local img="$1" tar
  if node_has "$img"; then log "$img 노드에 있음"; return 0; fi
  log "$img 적재"
  if ! docker image inspect "$img" >/dev/null 2>&1; then
    for try in 1 2 3; do docker pull -q "$img" >/dev/null && break; log "  pull 재시도 $try/3: $img"; sleep 3; done
    docker image inspect "$img" >/dev/null 2>&1 || { echo "오류: $img 받기 실패"; exit 1; }
  fi
  tar="$TMPD/$(echo "$img" | tr '/:' '__').tar"
  docker save --platform linux/arm64 "$img" -o "$tar"
  import_checked "$tar"; rm -f "$tar"
}
build_and_import "$ES_IMAGE"     "$APP_DIR/platform/data/es"
build_and_import "$SIM_IMAGE"    "$APP_DIR/services/fmc-simulator"
build_and_import "$TRACER_IMAGE" "$APP_DIR/services/fmc-tracer"
for img in "${REGISTRY_IMAGES[@]}"; do pull_and_import "$img"; done

# ---------- 3) 네임스페이스 ----------
kubectl apply -f "$APP_DIR/platform/k8s/base/namespaces.yaml" | sed 's/^/  /'

# ---------- 4) Secret (.env → 필요한 키만) ----------
python3 - "$ENV_FILE" "$TMPD" <<'PY'
import sys, pathlib
env = {}
for line in pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
need = ["POSTGRES_PASSWORD", "LITELLM_MASTER_KEY", "OLLAMA_BASE_URL"]
missing = [k for k in need if not env.get(k)]
if missing:
    sys.exit(f"오류: .env 에 값이 없는 키 {missing}")
out = pathlib.Path(sys.argv[2])
files = {
    "fmc-store-secrets": {"POSTGRES_PASSWORD": env["POSTGRES_PASSWORD"]},
    "fmc-app-secrets": {k: env[k] for k in ("POSTGRES_PASSWORD", "LITELLM_MASTER_KEY")},
    "fmc-ai-secrets": {k: env[k] for k in ("LITELLM_MASTER_KEY", "OLLAMA_BASE_URL")},   # FMC 전용 게이트웨이를 띄울 때만 씀
}
for name, kv in files.items():
    p = out / f"{name}.env"
    p.write_text("".join(f"{k}={v}\n" for k, v in kv.items()), encoding="utf-8")
    p.chmod(0o600)
PY
mksecret() {   # mksecret <ns> <name>
  kubectl create secret generic "$2" -n "$1" --from-env-file="$TMPD/$2.env" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  log "Secret $1/$2 적용 (키: $(cut -d= -f1 "$TMPD/$2.env" | tr '\n' ' '))"
}
mksecret fmc-store fmc-store-secrets
mksecret fmc-app fmc-app-secrets

# ---------- 5) AI 게이트웨이: 공유 판정 ----------
pf() {  # pf <ns> <svc> <local> <remote>
  kubectl port-forward -n "$1" "svc/$2" "$3:$4" >/dev/null 2>&1 & PIDS+=($!)
  for _ in $(seq 1 30); do nc -z 127.0.0.1 "$3" 2>/dev/null && return 0; sleep 0.5; done
  return 1
}
shared_ok() {   # 리테일 ai-gateway 가 Ready 이고, fmc-app-secrets 의 키로 /v1/models 별칭 3개가 보이면 0
  kubectl rollout status -n ai deploy/ai-gateway --timeout=60s >/dev/null 2>&1 || return 1
  pf ai ai-gateway 14009 4000 || return 1
  local key models
  key="$(kubectl get secret fmc-app-secrets -n fmc-app -o jsonpath='{.data.LITELLM_MASTER_KEY}' | base64 -d)"
  models="$(curl -s --max-time 10 http://127.0.0.1:14009/v1/models -H "Authorization: Bearer $key" \
    | python3 -c "import json,sys; print(','.join(sorted(m['id'] for m in json.load(sys.stdin)['data'])))" 2>/dev/null || true)"
  unset key
  [[ "$models" == "chat-large,chat-small,embed" ]]
}
if [[ "$AI_MODE" == shared ]] || { [[ "$AI_MODE" == auto ]] && shared_ok; }; then
  AI_URL="http://ai-gateway.ai.svc.cluster.local:4000"
  log "AI 게이트웨이: 리테일 ai/ai-gateway 공유(ADR-004) — 별칭 3개 확인"
else
  log "AI 게이트웨이: FMC 전용 fmc-ai/ai-gateway 기동(공유 게이트웨이 사용 불가 또는 FMC_AI_GATEWAY=fmc)"
  pull_and_import "$LITELLM_IMAGE"
  kubectl apply -k "$APP_DIR/platform/k8s/fallback/ai-gateway" | sed 's/^/  /'
  mksecret fmc-ai fmc-ai-secrets
  kubectl create configmap ai-gateway-config -n fmc-ai --from-file=config.yaml="$APP_DIR/platform/litellm/config.yaml" \
    --dry-run=client -o yaml | kubectl apply -f - | sed 's/^/  /'
  HASH="$(shasum -a 256 "$APP_DIR/platform/litellm/config.yaml" | cut -c1-16)"
  kubectl patch deploy ai-gateway -n fmc-ai --type merge \
    -p "{\"spec\":{\"template\":{\"metadata\":{\"annotations\":{\"fmc/config-hash\":\"$HASH\"}}}}}" | sed 's/^/  /'
  kubectl rollout status -n fmc-ai deploy/ai-gateway --timeout=600s | sed 's/^/  /'
  AI_URL="http://ai-gateway.fmc-ai.svc.cluster.local:4000"
fi
kubectl create configmap fmc-ai-endpoint -n fmc-app --from-literal=AI_GATEWAY_URL="$AI_URL" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
log "ConfigMap fmc-app/fmc-ai-endpoint: AI_GATEWAY_URL=$AI_URL"

# ---------- 6) 매니페스트 적용 + Ready 대기 ----------
log "kubectl apply -k platform/k8s/base"
kubectl apply -k "$APP_DIR/platform/k8s/base" | sed 's/^/  /'
log "Ready 대기"
for s in postgresql elasticsearch qdrant; do
  kubectl rollout status -n fmc-store "statefulset/$s" --timeout=600s | sed 's/^/  /'
done
kubectl wait --for=condition=Ready pod --all -n fmc-store --timeout=300s >/dev/null
log "완료 — 다음: bash app/scripts/apply-schemas.sh"
kubectl get pods -n fmc-store -o wide
