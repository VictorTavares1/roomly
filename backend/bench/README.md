# Testes de carga

Medem até onde o sistema escala (volume de dados e pedidos em simultâneo) e se as regras de
integridade aguentam. Não usam o assistente de IA: cada pedido gastaria tokens do Groq e mediria o
limite do plano gratuito, não o do sistema.

## Como repetir

Precisa do PostgreSQL do Compose (`docker compose up -d db`). Usa uma base própria (`roomly_bench`,
recriada em cada nível) e uma API à parte na porta 18000; nunca toca na base de desenvolvimento.

```bash
cd backend
bench/run_level.sh 10000   1000   50   1000  10k     # reservas, utilizadores, salas, reportes, nome
bench/run_level.sh 100000  10000  200  10000 100k
bench/run_level.sh 500000  50000  500  50000 500k
uv run python -m bench.summary bench/results/antes   # resume uma pasta de resultados
```

Em cada nível, cada cenário corre com a API recém-arrancada (um colapso não contamina o seguinte)
e com carga crescente: 1, 5, 10, 25, 50, 75, 100 e 200 pedidos em simultâneo, 6 s por degrau.
Pára o cenário quando há falhas (mais de 5%) ou o p95 passa dos 5 s. A corrida de reservas envia 10, 50,
100 e 200 pedidos ao mesmo tempo para a mesma sala e hora, 20 rondas cada.

## Limitações

- **Uma só máquina:** o gerador de carga, a API e o PostgreSQL partilham o mesmo portátil (16 processadores,
  15 GB de memória, o PostgreSQL do Compose sem afinação). Os valores absolutos dependem dela.
- **Dados sintéticos e regulares:** reservas seguidas de 1 hora em cada sala, sem picos nem horas
  mortas; um sistema real teria padrões mais irregulares.
- **Um só processo da API**, como no Compose.
- Cada ponto é **uma só medição** de 6 s: não há repetições nem intervalos de confiança.
- A primeira tentativa de medir (descartada) tinha um defeito do próprio teste: um colapso deixava o
  servidor atolado e contaminava o cenário seguinte. Por isso cada cenário reinicia a API.

## Resultados

Pasta `results/antes/`: medidos antes de qualquer correção. A pasta `results/depois/` terá a
repetição do mesmo teste depois das correções.
