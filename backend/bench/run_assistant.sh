#!/bin/bash
# Cenário do assistente: API real com um LLM falso e lento (bench/fake_llm_app.py), dados do nível
# de 10 mil reservas, e conversas em simultâneo enquanto uma sonda mede GET /api/rooms.
# Uso: bench/run_assistant.sh <etiqueta>      ex.: bench/run_assistant.sh antes
set -u
cd "$(dirname "$0")/.."
LABEL="$1"
export DATABASE_URL="postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly_bench"
export JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
export PYTHONPATH=.
export BENCH_LLM_DELAY="${BENCH_LLM_DELAY:-2}"
mkdir -p bench/results/logs bench/results/assistente
LOG="bench/results/logs/server_assistente_$LABEL.log"; : > "$LOG"

uv run python -m bench.seed --reservations 10000 --users 1000 --rooms 50 --reports 1000 \
  2>&1 | grep -E "^Base"
.venv/bin/uvicorn bench.fake_llm_app:app --host 127.0.0.1 --port 18000 \
  --timeout-graceful-shutdown 2 --log-level warning --no-access-log >> "$LOG" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT
for _ in $(seq 1 30); do
  curl -s -o /dev/null http://127.0.0.1:18000/openapi.json && break
  sleep 1
done
echo "=== assistente ($LABEL), LLM falso de ${BENCH_LLM_DELAY} s por conversa"
uv run python -m bench.load assistant --label "$LABEL" 2>&1 | grep --line-buffered -v JWT_SECRET
mv "bench/results/assistant_$LABEL.json" "bench/results/assistente/$LABEL.json"
echo "=== erros do servidor: $(grep -c 'Exception in ASGI' "$LOG"); QueuePool: $(grep -c QueuePool "$LOG")"
