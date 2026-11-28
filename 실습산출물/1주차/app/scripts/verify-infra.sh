#!/usr/bin/env bash
# =====================================================================
# FMC W1-P4-01 · 인프라 검증 게이트 — 결과를 표로 출력, 종료 코드 0=PASS 1=FAIL
#   1) fmc-store 파드 전부 Running·Ready, 공유 AI 게이트웨이 파드 Ready
#   2) LiteLLM(ConfigMap fmc-app/fmc-ai-endpoint 의 주소): /health/readiness 200, /v1/models 별칭 3개, 키 없는 요청 거부,
#      embed 1024차원, chat-small 응답
#   3) ES: _cat/plugins 에 analysis-nori, 별칭 fmc-kb 로 nori(ko_text)·std_lower 분석
#   4) Qdrant: 컬렉션 fmc_kb_v1 존재, 별칭 fmc-kb 로 1024·Cosine·payload 인덱스 7
#   5) PostgreSQL: 스키마 5개, 적재 Job 완료, bronze.trace > 0, collect_id 중복 0(FMC-F007-AC2),
#      fmc_ro 로그인·SELECT 가능, DELETE 거부(읽기 전용 트랜잭션·권한 둘 다), chat 읽기 거부
#   6) 리테일 영향 없음: http://localhost:8080/ 200, app·data·ai 파드 전부 Running·Ready
# 비밀(LiteLLM 키·fmc_ro 비밀번호)은 Secret 에서 변수·stdin 으로만 쓰고 출력하지 않는다(R-3).
# 출처(J-6): 리테일 실습산출물/1주차/app/scripts/verify-infra.sh 복사 후 수정(네임스페이스·이름 변경, Neo4j 제거, PG·리테일 점검 추가)
# 실행 (1주차 산출물 루트에서): bash app/scripts/verify-infra.sh
# =====================================================================
set -uo pipefail
PIDS=(); cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; }; trap cleanup EXIT
FAIL=0
row() { echo "| $1 | $2 | $3 | $4 |"; [[ "$3" == PASS ]] || FAIL=1; }
pf() { kubectl port-forward -n "$1" "svc/$2" "$3:$4" >/dev/null 2>&1 & PIDS+=($!)
       for _ in $(seq 1 30); do nc -z 127.0.0.1 "$3" 2>/dev/null && return 0; sleep 0.5; done; return 1; }
pods_ready() {  # pods_ready <ns> → "<전체> <준비 안 된 파드,…>" (Completed Job 파드는 뺀다)
  kubectl get pods -n "$1" -o json | python3 -c "
import json,sys
ps=[p for p in json.load(sys.stdin)['items'] if p['status'].get('phase')!='Succeeded']
bad=[p['metadata']['name'] for p in ps if p['status'].get('phase')!='Running' or not all(c.get('ready') for c in p['status'].get('containerStatuses',[]))]
print(len(ps), ','.join(bad) or '-')"
}
check_pods() {  # check_pods <ns> <표 이름>
  local st total bad; st="$(pods_ready "$1")"; total="${st%% *}"; bad="${st#* }"
  [[ "$bad" == "-" && "$total" -gt 0 ]] && row "$2" "전부 Running·Ready" PASS "$total/$total" || row "$2" "전부 Running·Ready" FAIL "준비 안 됨: $bad (전체 $total)"
}

echo "| 검사 | 기준 | 결과 | 값 |"; echo "|---|---|---|---|"

# ---------- 1) 파드 ----------
check_pods fmc-store "파드 (fmc-store)"
AI_URL="$(kubectl get cm fmc-ai-endpoint -n fmc-app -o jsonpath='{.data.AI_GATEWAY_URL}' 2>/dev/null)"
AI_NS="$(sed -E 's#http://ai-gateway\.([^.]+)\.svc.*#\1#' <<<"$AI_URL")"
[[ -n "$AI_URL" ]] && row "AI 게이트웨이 선택" "fmc-ai-endpoint 있음" PASS "$AI_URL" || row "AI 게이트웨이 선택" "fmc-ai-endpoint 있음" FAIL "없음"
check_pods "${AI_NS:-ai}" "파드 (${AI_NS:-ai}, AI 게이트웨이)"

# ---------- 2) LiteLLM ----------
pf "${AI_NS:-ai}" ai-gateway 14001 4000
KEY="$(kubectl get secret fmc-app-secrets -n fmc-app -o jsonpath='{.data.LITELLM_MASTER_KEY}' | base64 -d)"
L=http://127.0.0.1:14001
code="$(curl -s -o /dev/null -w '%{http_code}' "$L/health/readiness")"
[[ "$code" == 200 ]] && row "LiteLLM /health/readiness" "200" PASS "$code" || row "LiteLLM /health/readiness" "200" FAIL "$code"
models="$(curl -s "$L/v1/models" -H "Authorization: Bearer $KEY" | python3 -c "import json,sys; print(','.join(sorted(m['id'] for m in json.load(sys.stdin)['data'])))" 2>/dev/null)"
[[ "$models" == "chat-large,chat-small,embed" ]] && row "LiteLLM /v1/models 별칭(fmc-app 키)" "chat-small·chat-large·embed" PASS "$models" || row "LiteLLM /v1/models 별칭" "3개" FAIL "${models:-응답 없음}"
noauth="$(curl -s -o /dev/null -w '%{http_code}' "$L/v1/models")"
[[ "$noauth" == 401 || "$noauth" == 403 ]] && row "LiteLLM 키 없는 요청 거부" "401/403" PASS "$noauth" || row "LiteLLM 키 없는 요청 거부" "401/403" FAIL "$noauth"
dim="$(curl -s "$L/v1/embeddings" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"embed","input":"S6F11 이벤트 보고는 설비가 수집 이벤트를 호스트에 알리는 메시지다","metadata":{"tags":["fmc"]}}' \
  | python3 -c "import json,sys; print(len(json.load(sys.stdin)['data'][0]['embedding']))" 2>/dev/null)"
[[ "$dim" == 1024 ]] && row "embed 차원(bge-m3)" "1024" PASS "$dim" || row "embed 차원" "1024" FAIL "${dim:-오류}"
ans="$(curl -s --max-time 120 "$L/v1/chat/completions" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"chat-small","temperature":0,"max_tokens":20,"metadata":{"tags":["fmc"]},"messages":[{"role":"user","content":"한 단어로 대답: SECS/GEM에서 이벤트 보고 메시지 번호는? (예: S1F1)"}]}' \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['choices'][0]['message']['content'].strip().replace('|','/').replace(chr(10),' '))" 2>/dev/null)"
[[ -n "$ans" ]] && row "chat-small 응답(Ollama 경유)" "비어 있지 않음" PASS "$ans" || row "chat-small 응답" "비어 있지 않음" FAIL "오류"
unset KEY

# ---------- 3) Elasticsearch ----------
pf fmc-store elasticsearch 19201 9200
ES=http://127.0.0.1:19201
plug="$(curl -s "$ES/_cat/plugins?h=component" | tr -d ' ')"
grep -q analysis-nori <<<"$plug" && row "ES _cat/plugins" "analysis-nori" PASS "$plug" || row "ES _cat/plugins" "analysis-nori" FAIL "${plug:-없음}"
idx="$(curl -s "$ES/_alias/fmc-kb" | python3 -c "import json,sys; print(','.join(json.load(sys.stdin)))" 2>/dev/null)"
[[ "$idx" == fmc-kb-v1 ]] && row "ES 별칭 fmc-kb → 색인" "fmc-kb-v1" PASS "$idx" || row "ES 별칭 fmc-kb" "fmc-kb-v1" FAIL "${idx:-없음}"
toks="$(curl -s "$ES/fmc-kb/_analyze" -H 'Content-Type: application/json' -d '{"analyzer":"ko_text","text":"수집기는 이벤트 보고를 받는다"}' \
  | python3 -c "import json,sys; print(' '.join(t['token'] for t in json.load(sys.stdin)['tokens']))" 2>/dev/null)"
grep -qw "수집" <<<"$toks" && row "ES nori 분석(ko_text)" "'수집기는'→'수집' 포함" PASS "$toks" || row "ES nori 분석" "'수집' 토큰" FAIL "${toks:-오류}"
std="$(curl -s "$ES/fmc-kb/_analyze" -H 'Content-Type: application/json' -d '{"analyzer":"std_lower","text":"S6F11"}' \
  | python3 -c "import json,sys; print(' '.join(t['token'] for t in json.load(sys.stdin)['tokens']))" 2>/dev/null)"
[[ "$std" == s6f11 ]] && row "ES std_lower(메시지 번호)" "S6F11 → s6f11 한 토큰" PASS "$std" || row "ES std_lower" "s6f11" FAIL "${std:-오류}"

# ---------- 4) Qdrant ----------
pf fmc-store qdrant 16335 6333
ex="$(curl -s http://127.0.0.1:16335/collections/fmc_kb_v1/exists | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['exists'])" 2>/dev/null)"
qi="$(curl -s http://127.0.0.1:16335/collections/fmc-kb | python3 -c "import json,sys; r=json.load(sys.stdin)['result']; v=r['config']['params']['vectors']; print(v['size'], v['distance'], len(r.get('payload_schema',{})))" 2>/dev/null)"
[[ "$ex" == True && "$qi" == "1024 Cosine 7" ]] && row "Qdrant fmc_kb_v1 존재·별칭 fmc-kb" "True · 1024 Cosine · 인덱스 7" PASS "$ex · $qi" || row "Qdrant fmc_kb_v1" "존재·1024 Cosine·7" FAIL "${ex:-?} · ${qi:-?}"

# ---------- 5) PostgreSQL ----------
psql_admin() { kubectl exec -n fmc-store postgresql-0 -- psql -X -At -U postgres -d fmc -c "$1" 2>&1; }
psql_ro() {    # fmc_ro 로 서비스 주소(네트워크, scram 인증)에 접속. 비밀번호는 stdin 첫 줄 → PGPASSWORD
  kubectl get secret fmc-ro -n fmc-store -o jsonpath='{.data.FMC_RO_PASSWORD}' | base64 -d | \
    kubectl exec -i -n fmc-store postgresql-0 -- bash -c 'IFS= read -r PGPASSWORD || true; export PGPASSWORD
      psql -X -At -h postgresql.fmc-store.svc.cluster.local -U fmc_ro -d fmc -c "$1"' _ "$1" 2>&1
}
sch="$(psql_admin "select string_agg(schema_name, ',' order by schema_name) from information_schema.schemata where schema_name in ('bronze','silver','gold','ops','chat')")"
[[ "$sch" == "bronze,chat,gold,ops,silver" ]] && row "PG 스키마" "bronze·silver·gold·ops·chat" PASS "$sch" || row "PG 스키마" "5개" FAIL "$sch"
job="$(kubectl get job fmc-load -n fmc-app -o jsonpath='{.status.succeeded}' 2>/dev/null)"
[[ "$job" == 1 ]] && row "적재 Job fmc-load" "succeeded=1" PASS "$job" || row "적재 Job fmc-load" "succeeded=1" FAIL "${job:-없음}"
cnt="$(psql_admin "select count(*) from bronze.trace")"
[[ "$cnt" =~ ^[0-9]+$ && "$cnt" -gt 0 ]] && row "select count(*) from bronze.trace" "> 0" PASS "$cnt" || row "bronze.trace 건수" "> 0" FAIL "$cnt"
# 유일성 제약이 (run_id, collect_id)이므로 실행마다 따로 센다(2026-11-28 — 전에는 실행이 섞이면 거짓 FAIL)
dup="$(psql_admin "select coalesce(sum(d),0) from (select count(*) d from bronze.trace group by run_id, collect_id having count(*)>1) t")"
[[ "$dup" == 0 ]] && row "collect_id 중복(재생 2회 뒤, FMC-F007-AC2)" "0" PASS "$dup" || row "collect_id 중복" "0" FAIL "$dup"
roc="$(psql_ro "select count(*) from bronze.heartbeat")"
[[ "$roc" =~ ^[0-9]+$ && "$roc" -gt 0 ]] && row "fmc_ro 로그인·SELECT bronze.heartbeat" "건수 > 0" PASS "$roc" || row "fmc_ro SELECT" "건수 > 0" FAIL "$roc"
rod="$(psql_ro "delete from bronze.trace")"
grep -q "read-only transaction" <<<"$rod" && row "fmc_ro DELETE (기본 트랜잭션)" "거부: 읽기 전용" PASS "$(tr '\n' ' ' <<<"$rod")" || row "fmc_ro DELETE" "거부" FAIL "$rod"
rop="$(psql_ro "begin read write; delete from bronze.trace; rollback;")"
grep -q "permission denied for table trace" <<<"$rop" && row "fmc_ro DELETE (READ WRITE 로 우회 시도)" "거부: 권한 없음" PASS "$(grep -o 'ERROR.*' <<<"$rop" | head -1)" || row "fmc_ro DELETE 권한" "permission denied" FAIL "$rop"
roh="$(psql_ro "select count(*) from chat.message")"
grep -q "permission denied for schema chat" <<<"$roh" && row "fmc_ro chat 읽기" "거부: 권한 없음" PASS "$(grep -o 'ERROR.*' <<<"$roh" | head -1)" || row "fmc_ro chat 읽기" "permission denied" FAIL "$roh"

# ---------- 6) 리테일 영향 ----------
rc="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://localhost:8080/)"
[[ "$rc" == 200 ]] && row "리테일 http://localhost:8080/" "200" PASS "$rc" || row "리테일 http://localhost:8080/" "200" FAIL "$rc"
for ns in app data ai; do check_pods "$ns" "리테일 파드 ($ns)"; done

echo; [[ $FAIL == 0 ]] && echo "종합: PASS" || echo "종합: FAIL"; exit $FAIL
