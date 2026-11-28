#!/usr/bin/env bash
# =============================================================================
# W0-11 doctor (FMC) — FMC 실습을 시작할 수 있는지 종합 게이트 (macOS, 읽기 전용)
# =============================================================================
# 원본 과제: Windows scripts/doctor.ps1 (교수님 retail-chatbot 0주차).
# 재사용: 리테일 0주차 doctor (../../../../실습산출물/0주차/scripts/doctor.sh) 를 그대로 호출하고
#         결과 행을 가져온다(복사하지 않음 — J-5). FMC 기준이 다른 2행만 다시 판정한다.
#   - 8080 포트: 리테일 doctor는 "비어 있어야 PASS"(클러스터 만들기 전 기준).
#                FMC는 1주차 k3d `retail` 클러스터를 재사용하므로 "retail LB가 응답하면 PASS".
#   - Ollama 모델: 리테일 잠금은 qwen2.5:3b. FMC는 exaone3.5:7.8b(생성) + bge-m3(임베딩, 1024차원).
# FMC에만 있는 항목: Python 3.12(uv), Node(시제품 E 시험), .NET SDK(C# 학습판),
#                    트레이서 PostgreSQL(fmc-tracer-pg), k3d 노드 Ready, 디스크 여유, 시뮬레이터 계약 게이트.
#
# 원칙: 읽기 전용 — 설치·삭제·설정 변경 없음. --full 일 때만 FMC 코드 테스트를 실행(파일 쓰기 없음, 캐시 제외).
# 비밀: .env 값은 출력하지 않는다.
#
# 실행 (jang_retail-chatbot/실습산출물/0주차 폴더에서):
#   bash scripts/doctor-fmc.sh          # 빠른 점검 (약 30초)
#   bash scripts/doctor-fmc.sh --full   # + FMC 코드 테스트(시뮬레이터·트레이서·C# 학습판, 약 2분)
# 종료 코드: FAIL 이 하나라도 있으면 1, 아니면 0 (WARN 은 통과)
# =============================================================================
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"                 # jang_retail-chatbot/실습산출물/0주차
ROOT="$(cd "$HERE/../../.." && pwd)"                      # 저장소 루트
RETAIL_DOCTOR="$ROOT/실습산출물/0주차/scripts/doctor.sh"
SVC="$ROOT/산출물/services"
FULL=0; [ "${1:-}" = --full ] && FULL=1
OLLAMA="${OLLAMA_HOST_URL:-http://localhost:11434}"       # 호스트에서 본 주소(클러스터 안 주소는 .env OLLAMA_BASE_URL)
GEN_MODEL="exaone3.5:7.8b"; EMB_MODEL="bge-m3"; EMB_DIM=1024
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
ROWS=""; NP=0; NW=0; NF=0
add() { # add <항목> <PASS|WARN|FAIL> <근거> <조치>
  case $2 in PASS) NP=$((NP+1));; WARN) NW=$((NW+1));; FAIL) NF=$((NF+1));; esac
  ROWS="${ROWS}| $1 | **$2** | $3 | ${4:--} |\n"
  printf "  %-30s %-4s %s\n" "$1" "$2" "$3"
}
echo "== W0-11 doctor (FMC) | $(date '+%F %T') | 모드: $([ $FULL = 1 ] && echo full || echo quick) =="

# ---- A. 리테일 0주차 doctor 재사용 -------------------------------------------
if [ -f "$RETAIL_DOCTOR" ]; then
  bash "$RETAIL_DOCTOR" >"$TMP/retail" 2>&1
  # 결과 표 행: | 항목 | **결과** | 근거 | 조치 |
  grep -E '^\| .+ \| \*\*(PASS|WARN|FAIL)\*\* \|' "$TMP/retail" | while IFS= read -r line; do echo "$line"; done >"$TMP/rows"
  while IFS='|' read -r _ item res why fix _; do
    item=$(echo "$item" | sed 's/^ *//;s/ *$//'); res=$(echo "$res" | tr -d '* ')
    why=$(echo "$why" | sed 's/^ *//;s/ *$//'); fix=$(echo "$fix" | sed 's/^ *//;s/ *$//')
    case "$item" in
      "8080 포트"*|"Ollama 모델"*) continue ;;               # 아래 B에서 FMC 기준으로 다시 판정
      "k3d 스모크"*) continue ;;                              # FMC는 기존 클러스터 상태(B-6)로 대신
    esac
    add "$item ←리테일" "$res" "$why" "$fix"
  done <"$TMP/rows"
else
  add "리테일 doctor" FAIL "없음: $RETAIL_DOCTOR" "리테일 0주차 scripts 확인"
fi

# ---- B. FMC 기준 항목 --------------------------------------------------------
# B-1 8080: retail 클러스터 LB 응답
code=$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://localhost:8080/ || true)
if [ "$code" = 200 ]; then add "8080 = retail LB (W0-05)" PASS "HTTP 200 — 1주차 k3d retail 클러스터가 사용 중(재사용)"
elif [ "$code" = 000 ] && ! lsof -nP -iTCP:8080 -sTCP:LISTEN >/dev/null 2>&1; then add "8080 = retail LB (W0-05)" WARN "비어 있음 — 클러스터가 꺼져 있음" "리테일 1주차 cluster-up 스크립트로 기동"
else add "8080 = retail LB (W0-05)" FAIL "HTTP $code — 다른 프로세스가 점유" "lsof -nP -iTCP:8080 로 확인(임의 종료 금지)"; fi

# B-2 Ollama 모델 존재
if curl -s -m 5 "$OLLAMA/api/tags" >"$TMP/tags" 2>/dev/null; then
  miss=""
  for m in "$GEN_MODEL" "$EMB_MODEL"; do grep -q "\"name\":\"$m" "$TMP/tags" || miss="$miss $m"; done
  if [ -z "$miss" ]; then add "Ollama 모델 FMC (W0-06)" PASS "$GEN_MODEL · $EMB_MODEL 있음"
  else add "Ollama 모델 FMC (W0-06)" FAIL "누락:$miss" "ollama pull <모델> (용량 확인 후)"; fi
else add "Ollama 모델 FMC (W0-06)" FAIL "$OLLAMA 응답 없음" "Ollama 앱 실행"; fi

# B-3 생성 1회(짧게) — 지연 측정
t0=$(date +%s.%N 2>/dev/null || python3 -c 'import time;print(time.time())')
curl -s -m 120 "$OLLAMA/api/generate" -d "{\"model\":\"$GEN_MODEL\",\"prompt\":\"설비 데이터 끊김을 한 문장으로 설명해.\",\"stream\":false,\"options\":{\"num_predict\":24}}" >"$TMP/gen" 2>/dev/null
t1=$(date +%s.%N 2>/dev/null || python3 -c 'import time;print(time.time())')
sec=$(awk -v a="$t0" -v b="$t1" 'BEGIN{printf "%.1f", b-a}')
head30=$(python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));print(d.get("response","")[:30].replace("\n"," "))' "$TMP/gen" 2>/dev/null)
if [ -n "$head30" ]; then add "생성 호출 $GEN_MODEL" PASS "${sec}초(첫 호출은 모델 적재 포함) — \"$head30…\""
else add "생성 호출 $GEN_MODEL" FAIL "응답 없음(${sec}초)" "ollama run $GEN_MODEL 로 직접 확인"; fi

# B-4 임베딩 차원
curl -s -m 60 "$OLLAMA/api/embed" -d "{\"model\":\"$EMB_MODEL\",\"input\":\"S6F11 이벤트 보고\"}" >"$TMP/emb" 2>/dev/null
dim=$(python3 -c 'import json,sys;print(len(json.load(open(sys.argv[1]))["embeddings"][0]))' "$TMP/emb" 2>/dev/null || echo 0)
if [ "$dim" = "$EMB_DIM" ]; then add "임베딩 차원 $EMB_MODEL" PASS "$dim차원(인덱스 설계 1024와 일치)"
else add "임베딩 차원 $EMB_MODEL" FAIL "$dim차원(기대 $EMB_DIM)" "모델 태그 확인"; fi

# B-5 Python 3.12 (uv)
pv=$(uv run --no-project --python 3.12 python -c 'import sys;print(sys.version.split()[0])' 2>/dev/null)
case "$pv" in 3.12.*) add "Python 3.12 (uv)" PASS "uv $(uv --version | awk '{print $2}') · Python $pv";;
  *) add "Python 3.12 (uv)" FAIL "uv로 3.12 실행 실패" "uv python install 3.12";; esac

# B-6 Node (시제품 E 판정 시험 node --test)
nv=$(node -v 2>/dev/null | tr -d v); nmaj=${nv%%.*}
if [ -n "$nv" ] && [ "$nmaj" -ge 20 ]; then add "Node ≥ 20 (시제품 E)" PASS "v$nv"
else add "Node ≥ 20 (시제품 E)" FAIL "${nv:-없음}" "nvm install --lts"; fi

# B-7 .NET SDK (C# 학습판 net7.0)
if dotnet --list-sdks 2>/dev/null | grep -q '^7\.'; then add ".NET SDK 7 (C# 학습판)" PASS "$(dotnet --list-sdks | awk '{print $1}' | tr '\n' ' ')"
else add ".NET SDK 7 (C# 학습판)" WARN "net7.0 SDK 없음" "C# 학습판을 돌릴 때만 필요"; fi

# B-8 트레이서 PostgreSQL
st=$(docker ps --filter name=^fmc-tracer-pg$ --format '{{.Status}}' 2>/dev/null)
if [ -n "$st" ] && docker exec fmc-tracer-pg pg_isready -U fmc -d fmc >/dev/null 2>&1; then
  add "트레이서 PG (fmc-tracer-pg)" PASS "$st · pg_isready OK · 127.0.0.1:55432"
elif [ -n "$st" ]; then add "트레이서 PG (fmc-tracer-pg)" FAIL "$st · pg_isready 실패" "docker logs fmc-tracer-pg"
else add "트레이서 PG (fmc-tracer-pg)" WARN "컨테이너 없음/중지 — PG 통합 시험 5개가 건너뛰어짐" "산출물/services/fmc-tracer/README.md 의 docker run"; fi

# B-9 k3d retail 노드
if kubectl get nodes --no-headers >"$TMP/nodes" 2>/dev/null; then
  tot=$(wc -l <"$TMP/nodes" | tr -d ' '); rdy=$(awk '$2=="Ready"' "$TMP/nodes" | wc -l | tr -d ' ')
  if [ "$tot" -gt 0 ] && [ "$tot" = "$rdy" ]; then add "k3d retail 노드" PASS "Ready $rdy/$tot ($(kubectl config current-context))"
  else add "k3d retail 노드" FAIL "Ready $rdy/$tot" "kubectl get nodes"; fi
else add "k3d retail 노드" WARN "클러스터 접근 불가" "리테일 1주차 cluster-up"; fi

# B-10 디스크
free=$(df -g / | awk 'NR==2{print $4}')
if [ "$free" -ge 30 ]; then add "디스크 여유 ≥ 30 GiB" PASS "${free} GiB"
else add "디스크 여유 ≥ 30 GiB" WARN "${free} GiB" "캐시 정리(docker system prune -a 금지)"; fi

# B-11 시뮬레이터 계약 게이트(샘플)
if (cd "$SVC/fmc-simulator" && uv run -q fmc-validate sample >"$TMP/val" 2>&1); then
  add "시뮬레이터 계약 게이트" PASS "$(tail -1 "$TMP/val" | cut -c1-80)"
else add "시뮬레이터 계약 게이트" FAIL "$(tail -1 "$TMP/val" | cut -c1-80)" "산출물/services/fmc-simulator 확인"; fi

# B-12 FMC 환경 변수 키(.env.example 대비, 값은 보지 않음)
EX="$HERE/../../.env.example"
if [ -f "$EX" ]; then
  keys=$(grep -E '^[A-Z][A-Z0-9_]*=' "$EX" | cut -d= -f1)
  set_n=0; unset_n=0
  for k in $keys; do
    if [ -n "${!k:-}" ] || grep -qE "^$k=.+" "$ROOT/.env" 2>/dev/null; then set_n=$((set_n+1)); else unset_n=$((unset_n+1)); fi
  done
  add "FMC 환경 변수 키 (W0-09)" PASS "키 $(echo $keys | wc -w | tr -d ' ')개 — 설정 $set_n · 비어 있음 $unset_n(비면 코드 기본값 사용)"
else add "FMC 환경 변수 키 (W0-09)" FAIL "jang_retail-chatbot/.env.example 없음" "W0-09"; fi

# ---- C. --full: FMC 코드 테스트 ---------------------------------------------
if [ $FULL = 1 ]; then
  for s in fmc-simulator fmc-tracer; do
    out=$(cd "$SVC/$s" && uv run -q pytest -q 2>&1 | tail -1)
    if echo "$out" | grep -q "passed" && ! echo "$out" | grep -qE "failed|error"; then add "테스트 $s" PASS "$out"
    else add "테스트 $s" FAIL "$out" "cd 산출물/services/$s && uv run pytest -v"; fi
  done
  out=$(cd "$SVC/fmc-walkthrough-cs" && dotnet run 2>&1 | tail -1)
  if [ $? -eq 0 ] && echo "$out" | grep -q "통과"; then add "C# 학습판 대조" PASS "$out"
  else add "C# 학습판 대조" WARN "$out" "cd 산출물/services/fmc-walkthrough-cs && dotnet run"; fi
else
  add "FMC 코드 테스트" WARN "건너뜀 (quick 모드)" "bash scripts/doctor-fmc.sh --full"
fi

# ---- 출력 -------------------------------------------------------------------
echo
echo "| 항목 | 결과 | 근거 | 조치 |"
echo "|---|---|---|---|"
printf "%b" "$ROWS"
echo
echo "합계: PASS $NP / WARN $NW / FAIL $NF"
if [ $NF -gt 0 ]; then echo "판정: FAIL 항목 조치 필요"; exit 1; else echo "판정: FMC 1주차 시작 가능"; exit 0; fi
