# Resultados (antes)

Tempo da resposta (mediana, p50) com 1 pedido de cada vez, e pedidos por segundo no pico.

| Cenário | 10k: 1 pedido | 100k: 1 pedido | 500k: 1 pedido | pico req/s (10k) |
|---|---|---|---|---|
| salas | 9 ms | 50 ms | 233 ms | 210.0 |
| disponibilidade | 9 ms | 32 ms | 139 ms | 238.6 |
| calendario_mes | 136 ms | 1076 ms | 5010 ms | 7.4 |
| dashboard | 16 ms | 54 ms | 205 ms | 133.2 |
| minhas_reservas | 8 ms | 15 ms | 45 ms | 225.9 |
| reservas_da_sala | 8 ms | 17 ms | 47 ms | 211.1 |
| utilizadores | 14 ms | 167 ms | 963 ms | 65.8 |
| reportes | 15 ms | 159 ms | 818 ms | 70.5 |
| todas_as_reservas | 160 ms | 1785 ms | - | 6.3 |

Concorrência: primeiro degrau com falhas (cenários paginados).

- 10k: [75] pedidos em simultâneo
- 100k: [75] pedidos em simultâneo
- 500k: [75] pedidos em simultâneo

Corrida de reservas (mesma sala e hora). Rondas com exatamente 1 aceite / duplicadas / erros 500:

| Nível | 10 | 50 | 100 | 200 |
|---|---|---|---|---|
| 10k | 20/20 · 0 · 0 | 20/20 · 0 · 0 | 20/20 · 0 · 0 | 20/20 · 0 · 438 |
| 100k | 20/20 · 0 · 0 | 20/20 · 0 · 0 | 20/20 · 0 · 0 | 20/20 · 0 · 605 |
| 500k | 20/20 · 0 · 0 | 20/20 · 0 · 0 | 20/20 · 0 · 174 | 20/20 · 0 · 917 |
