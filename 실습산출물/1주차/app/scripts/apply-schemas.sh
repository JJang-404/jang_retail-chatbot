#!/usr/bin/env bash
# =====================================================================
# FMC W1-P4-01 · 스키마 적용 (멱등) — cluster-up.sh 다음에 실행
#   - PostgreSQL    : V1__init.sql(bronze·silver·gold·ops·chat) + V2__indexes.sql(조회 인덱스, W1-P3-06-J)
#                     + grant_ro.sql(읽기 전용 역할 fmc_ro). V2 는 CREATE INDEX CONCURRENTLY IF NOT EXISTS 라 다시 실행해도 되고
#                     실시간 적재 중에도 쓰기를 막지 않는다(psql 에 -1 을 붙이지 않는다 — CONCURRENTLY 는 트랜잭션 블록 밖에서만).
#                     fmc_ro 비밀번호는 처음 실행 때 생성해 Secret fmc-ro(fmc-store·fmc-app)에 넣고, 이후에는 그 값을 다시 쓴다.
#                     비밀번호는 명령줄 인자·출력에 남기지 않는다 — Secret → 파이프(stdin) → 파드 안 환경 변수(R-3).
#   - Elasticsearch : 색인 fmc-kb-v1 + 별칭 fmc-kb (app/platform/data/es-index-kb.json, 없을 때만 생성)
#   - Qdrant        : 컬렉션 fmc_kb_v1 + payload 인덱스 + 별칭 fmc-kb (app/platform/data/qdrant-kb.json)
# 출처(J-6): 리테일 실습산출물/1주차/app/scripts/apply-schemas.sh 복사 후 수정
#   바꾼 것: 네임스페이스 data → fmc-store, 색인·컬렉션 이름(kb → fmc-kb), Neo4j 단계 제거, PostgreSQL 단계 추가
#   (리테일은 서비스 Flyway 가 PG 스키마를 만들지만, FMC 는 적재 Job·fmc_ro 가 서비스보다 먼저 필요하다).
# 실행 (1주차 산출물 루트에서): bash app/scripts/apply-schemas.sh
# =====================================================================
set -euo pipefail
trap 'echo "오류: 줄 $LINENO 에서 실패: $BASH_COMMAND" >&2' ERR
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$APP_DIR/platform/data"
NS=fmc-store
TMPD="$(mktemp -d)"
PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; rm -rf "$TMPD"; }
trap cleanup EXIT
log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

pf() {  # pf <ns> <svc> <local> <remote> — 로컬 포트는 리테일 스크립트(19200·16333)와 겹치지 않게
  kubectl port-forward -n "$1" "svc/$2" "$3:$4" >/dev/null 2>&1 & PIDS+=($!)
  for _ in $(seq 1 30); do nc -z 127.0.0.1 "$3" 2>/dev/null && return 0; sleep 0.5; done
  echo "포트 포워딩 실패: $2"; return 1
}

# ---------- fmc_ro 비밀번호 Secret ----------
secret_val() { kubectl get secret "$2" -n "$1" -o jsonpath="{.data.$3}" 2>/dev/null | base64 -d; }
if kubectl get secret fmc-ro -n "$NS" >/dev/null 2>&1; then
  log "Secret $NS/fmc-ro 이미 있음 — 기존 비밀번호 사용"
  secret_val "$NS" fmc-ro FMC_RO_PASSWORD | python3 -c "import sys; print('FMC_RO_PASSWORD='+sys.stdin.read())" > "$TMPD/fmc-ro.env"
else
  python3 -c "import secrets; print('FMC_RO_PASSWORD='+secrets.token_urlsafe(24))" > "$TMPD/fmc-ro.env"
  log "fmc_ro 비밀번호 생성(값은 출력하지 않음)"
fi
chmod 600 "$TMPD/fmc-ro.env"
for ns in fmc-store fmc-app; do   # fmc-app: fmc-agent NL2SQL 이 fmc_ro 로 접속(W1-P4-04)
  kubectl create secret generic fmc-ro -n "$ns" --from-env-file="$TMPD/fmc-ro.env" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  log "Secret $ns/fmc-ro 적용 (키: FMC_RO_PASSWORD)"
done

# ---------- PostgreSQL ----------
PG_POD=postgresql-0
kubectl exec -n "$NS" "$PG_POD" -- mkdir -p /tmp/fmc-sql
kubectl cp "$DATA/postgres/V1__init.sql" "$NS/$PG_POD:/tmp/fmc-sql/V1__init.sql" >/dev/null
kubectl cp "$DATA/postgres/V2__indexes.sql" "$NS/$PG_POD:/tmp/fmc-sql/V2__indexes.sql" >/dev/null
kubectl cp "$DATA/postgres/grant_ro.sql" "$NS/$PG_POD:/tmp/fmc-sql/grant_ro.sql" >/dev/null
# 파드 안 로컬 소켓으로 관리 계정(postgres) 접속. 비밀번호는 stdin 첫 줄로 받아 환경 변수 FMC_RO_PASSWORD 로만 넘긴다(grant_ro.sql 의 \getenv).
secret_val "$NS" fmc-ro FMC_RO_PASSWORD | kubectl exec -i -n "$NS" "$PG_POD" -- bash -c '
  IFS= read -r FMC_RO_PASSWORD || true; export FMC_RO_PASSWORD
  psql -X -q -v ON_ERROR_STOP=1 -U postgres -d fmc -f /tmp/fmc-sql/V1__init.sql -f /tmp/fmc-sql/V2__indexes.sql -f /tmp/fmc-sql/grant_ro.sql
  rm -rf /tmp/fmc-sql' | sed 's/^/  /'
log "PostgreSQL: V1__init.sql + V2__indexes.sql + grant_ro.sql 적용"
kubectl exec -n "$NS" "$PG_POD" -- psql -X -At -U postgres -d fmc -c \
  "select string_agg(schema_name, ',' order by schema_name) from information_schema.schemata where schema_name in ('bronze','silver','gold','ops','chat')" \
  | sed 's/^/  스키마: /'

# ---------- Elasticsearch ----------
pf "$NS" elasticsearch 19201 9200
ES=http://127.0.0.1:19201
if [[ "$(curl -s -o /dev/null -w '%{http_code}' -I "$ES/fmc-kb-v1")" == 200 ]]; then
  log "ES 색인 fmc-kb-v1 이미 있음"
else
  body="$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); d.pop('_comment',None); print(json.dumps(d))" "$DATA/es-index-kb.json")"
  curl -sf -X PUT "$ES/fmc-kb-v1" -H 'Content-Type: application/json' -d "$body" >/dev/null
  log "ES 색인 fmc-kb-v1 + 별칭 fmc-kb 생성"
fi

# ---------- Qdrant ----------
pf "$NS" qdrant 16335 6333
Q=http://127.0.0.1:16335
qj() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps(eval(sys.argv[2])))" "$DATA/qdrant-kb.json" "$1"; }
COLL="$(qj "d['collection_name']" | tr -d '"')"
ALIAS="$(qj "d['alias_name']" | tr -d '"')"
if curl -sf "$Q/collections/$COLL/exists" | python3 -c "import json,sys; sys.exit(0 if json.load(sys.stdin)['result']['exists'] else 1)"; then
  log "Qdrant 컬렉션 $COLL 이미 있음"
else
  curl -sf -X PUT "$Q/collections/$COLL" -H 'Content-Type: application/json' -d "$(qj "d['create']")" >/dev/null
  log "Qdrant 컬렉션 $COLL 생성"
fi
n="$(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))['payload_indexes']))" "$DATA/qdrant-kb.json")"
for i in $(seq 0 $((n-1))); do   # 이미 있는 인덱스를 다시 만들어도 오류가 나지 않는다
  curl -sf -X PUT "$Q/collections/$COLL/index?wait=true" -H 'Content-Type: application/json' -d "$(qj "d['payload_indexes'][$i]")" >/dev/null
done
log "Qdrant payload 인덱스 $n개 적용"
if curl -sf "$Q/aliases" | python3 -c "import json,sys; sys.exit(0 if any(a['alias_name']==sys.argv[1] for a in json.load(sys.stdin)['result']['aliases']) else 1)" "$ALIAS"; then
  log "Qdrant 별칭 $ALIAS 이미 있음"
else
  curl -sf -X POST "$Q/collections/aliases" -H 'Content-Type: application/json' -d "$(qj "d['alias_actions']")" >/dev/null
  log "Qdrant 별칭 $ALIAS → $COLL 생성"
fi
log "완료 — 다음: 적재 Job(kubectl apply -f app/platform/k8s/base/jobs/fmc-load.yaml) → bash app/scripts/verify-infra.sh"
