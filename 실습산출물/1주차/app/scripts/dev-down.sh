#!/usr/bin/env bash
# FMC 로컬 실연동 정리 — dev-up.sh 가 띄운 프로세스만 끈다(PID 파일 기준, 다른 프로세스는 건드리지 않음).
set -u
RUN="${FMC_DEV_RUN_DIR:-${TMPDIR:-/tmp}/fmc-dev}"
[ -f "$RUN/pids" ] || { echo "PID 파일 없음: $RUN/pids"; exit 0; }
while read -r pid name; do
  if kill "$pid" 2>/dev/null; then echo "  종료 $name($pid)"; fi
done <"$RUN/pids"
: > "$RUN/pids"
sleep 2
left=$(lsof -nP -iTCP -sTCP:LISTEN 2>/dev/null | awk '{print $9}' | grep -cE ':(8000|8001|8081|8082|8090|18080|15432|19201|16335|14001)$' || true)
echo "남은 LISTEN 포트: $left"
