#!/usr/bin/env bash
# W2-P1-01 미니 평가(S1~S4 × 5문항 + 첫 token 지연). 실행 중인 로컬 스택에 호출만 한다.
# 전제: dev-up.sh 로 게이트웨이 18080·검색 8001 이 떠 있음(끄거나 다시 띄우지 않는다).
# 실행: bash app/scripts/quick-eval.sh [--only S3,S4]      (2주차 폴더에서)
# 결과: P1_기획/quick-eval/<RUN_TS>/{per_item.jsonl,metrics.json,stack_snapshot.json,run.log}
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"          # 2주차/app
ROOT="$(cd "$HERE/.." && pwd)"                      # 2주차
RUN_TS="${RUN_TS:-$(date +%y%m%d%H%M)}"             # 시작 때 한 번 정한다(R-5)
OUT="$ROOT/P1_기획/quick-eval/$RUN_TS"
mkdir -p "$OUT"
for url in "http://127.0.0.1:18080/actuator/health/readiness" "http://127.0.0.1:8001/healthz"; do
  curl -s -o /dev/null -m 3 "$url" || { echo "✗ $url 응답 없음 — dev-up.sh 확인"; exit 2; }
done
echo "RUN_TS=$RUN_TS → $OUT"
python3.12 -I "$HERE/eval/quick_eval.py" --out "$OUT" "$@" 2>&1 | tee "$OUT/run.log"
