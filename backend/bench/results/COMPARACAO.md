# Antes e depois

## Tempo de resposta (mediana), com 1 pedido de cada vez

| Cenário | 10 mil | 100 mil | 500 mil | Ganho a 500 mil |
|---|---|---|---|---|
| Listar salas | 9 ms → 7 ms | 50 ms → 11 ms | 233 ms → 20 ms | 11.5× |
| Salas livres num intervalo | 9 ms → 6 ms | 32 ms → 8 ms | 139 ms → 14 ms | 9.6× |
| Dashboard | 16 ms → 14 ms | 54 ms → 44 ms | 205 ms → 162 ms | 1.3× |
| Minhas reservas | 8 ms → 7 ms | 15 ms → 7 ms | 45 ms → 7 ms | 6.7× |
| Reservas de uma sala | 8 ms → 7 ms | 17 ms → 9 ms | 47 ms → 8 ms | 5.8× |
| Calendário do mês | 136 ms → 135 ms | 1.1 s → 1.1 s | 5.0 s → 4.9 s | igual |
| Listar utilizadores (sem paginação) | 14 ms → 14 ms | 167 ms → 167 ms | 963 ms → 985 ms | igual |
| Listar reportes (sem paginação) | 15 ms → 16 ms | 159 ms → 162 ms | 818 ms → 831 ms | igual |
| Todas as reservas (sem paginação) | 160 ms → 160 ms | 1.8 s → 1.8 s | - | - |

## Pedidos por segundo com 50 em simultâneo (cenários paginados)

| Cenário | 10 mil | 100 mil | 500 mil |
|---|---|---|---|
| Listar salas | 198 → 189 | 84 → 121 | 23 → 72 |
| Salas livres num intervalo | 212 → 239 | 160 → 234 | 45 → 225 |
| Dashboard | 130 → 125 | 92 → 105 | 29 → 36 |
| Minhas reservas | 216 → 218 | 200 → 221 | 128 → 222 |
| Reservas de uma sala | 194 → 205 | 184 → 190 | 123 → 204 |

## Onde a API deixa de responder (pedidos em simultâneo)

| Nível | Antes | Depois |
|---|---|---|
| 10k | colapso aos 75 | sem falhas até 200 |
| 100k | colapso aos 75 | sem falhas até 200 |
| 500k | colapso aos 75 | sem falhas até 200 |

## Corrida de reservas para a mesma sala e hora

Em cada ronda, todos os pedidos pedem o mesmo horário: o esperado é aceitar 1.

| Nível | Pedidos | Antes | Depois |
|---|---|---|---|
| 10k | 10 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 10k | 50 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 10k | 100 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 10k | 200 | 1 aceite em 20/20; duplicadas 0; erros 500: 438; timeouts: 57 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 100k | 10 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 100k | 50 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 100k | 100 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 100k | 200 | 1 aceite em 20/20; duplicadas 0; erros 500: 605; timeouts: 256 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 500k | 10 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 500k | 50 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 500k | 100 | 1 aceite em 20/20; duplicadas 0; erros 500: 174; timeouts: 0 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
| 500k | 200 | 1 aceite em 20/20; duplicadas 0; erros 500: 917; timeouts: 594 | 1 aceite em 20/20; duplicadas 0; erros 500: 0; timeouts: 0 |
