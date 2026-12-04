#!/bin/bash
# Corre um nível completo do teste de carga. Cada cenário corre com a API recém-arrancada (um
# colapso num cenário não contamina o seguinte) e os erros do servidor ficam em results/logs/.
# Uso: bench/run_level.sh <reservas> <utilizadores> <salas> <reportes> <etiqueta>
#   ex.: bench/run_level.sh 100000 10000 200 10000 100k
set -u
cd "$(dirname "$0")/.."
N="$1"; USERS="$2"; ROOMS="$3"; REPORTS="$4"; LABEL="$5"
export DATABASE_URL="postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly_bench"
export JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
export PYTHONPATH=.
mkdir -p bench/results/logs
rm -f "bench/results/ramp_$LABEL.json" "bench/results/race_$LABEL.json"
LOG="bench/results/logs/server_$LABEL.log"; : > "$LOG"
PID=""

start_server() {
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 18000 --timeout-graceful-shutdown 2 \
    --log-level warning --no-access-log >> "$LOG" 2>&1 &
  PID=$!
  for _ in $(seq 1 30); do
    curl -s -o /dev/null http://127.0.0.1:18000/openapi.json && return 0
    sleep 1
  done
  return 1
}
stop_server() { [ -n "$PID" ] && kill "$PID" 2>/dev/null && wait "$PID" 2>/dev/null; PID=""; }
trap stop_server EXIT

echo "=== $LABEL: a criar os dados ($(date +%H:%M))"
uv run python -m bench.seed --reservations "$N" --users "$USERS" --rooms "$ROOMS" \
  --reports "$REPORTS" 2>&1 | grep -v -E 'JWT_SECRET|alembic.runtime'

SCENARIOS="salas disponibilidade calendario_mes dashboard minhas_reservas reservas_da_sala utilizadores reportes"
# "todas_as_reservas" devolve a tabela inteira (sem paginação): só em tabelas pequenas.
if [ "$N" -le 200000 ]; then SCENARIOS="$SCENARIOS todas_as_reservas"; fi

for S in $SCENARIOS; do
  start_server || { echo "A API não arrancou para $S"; continue; }
  uv run python -m bench.load ramp --label "$LABEL" --server-pid "$PID" --scenarios "$S" \
    2>&1 | grep --line-buffered -v JWT_SECRET
  stop_server
done

echo "=== $LABEL: corrida de reservas simultâneas"
start_server && uv run python -m bench.load race --label "$LABEL" --concurrency 10 50 100 200 \
  --rounds 20 2>&1 | grep --line-buffered -v JWT_SECRET
stop_server
echo "=== $LABEL: fim ($(date +%H:%M)); erros do servidor: $(grep -c 'Error\|Exception' "$LOG")"
