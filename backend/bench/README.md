# Testes de carga

Medem até onde o sistema escala (volume de dados e pedidos em simultâneo) e se as regras de
integridade aguentam. Não usam o assistente de IA: cada pedido gastaria tokens do Groq e mediria o
limite do plano gratuito, não o do sistema.

## Resultados em resumo

Medidos antes e depois de três correções, com o mesmo teste. Tabela completa, nível a nível, em
[`results/COMPARACAO.md`](results/COMPARACAO.md); resultados em bruto em `results/antes/` e
`results/depois/`.

| Com 500 mil reservas e 50 mil utilizadores (1 pedido de cada vez) | Antes | Depois |
|---|---|---|
| Listar salas | 233 ms | 20 ms |
| Salas livres num intervalo | 139 ms | 14 ms |
| Minhas reservas | 45 ms | 7 ms |
| Reservas de uma sala | 47 ms | 8 ms |
| Dashboard | 205 ms | 162 ms |

| Pedidos em simultâneo | Antes | Depois |
|---|---|---|
| Onde a API deixa de responder | **75** (em todos os níveis, mesmo com 10 mil reservas) | sem falhas até 200 (o máximo testado) |
| 200 pedidos para a mesma sala e hora: erros 500 | 438 a 917, mais timeouts | **0** |
| Reservas duplicadas (todas as rondas) | 0 | 0 |

Medido num só portátil, com dados sintéticos e uma medição de 6 s por ponto (ver Limitações).

## O que se encontrou e como se corrigiu

**1. A API colapsava com 75 pedidos em simultâneo.** Todos davam timeout, qualquer que fosse o
volume de dados. O registo do servidor mostrou 40 pedidos parados na mesma linha (a validação do
token) à espera de uma ligação à base de dados, e 40 é o número de threads do servidor. Cada
pedido agarra uma ligação logo no início e só a larga no fim, mas para continuar precisa de outra
thread; com mais pedidos dentro da aplicação do que ligações (15) mais threads (40), as threads
esperam por ligações e as ligações esperam por threads. A correção é um limite de pedidos em
curso abaixo dessa soma (`app/core/concurrency.py`): os restantes esperam à entrada. Isolada
(`results/parcial/`), esta correção bastou para tirar o colapso, o que confirma a causa.

**2. As listagens abrandavam com os dados.** O `EXPLAIN ANALYZE` mostrou duas causas. O
`expire_pending`, que corre em quase todos os pedidos, lia a tabela inteira (498 080 linhas lidas
para encontrar 2 000): resolvido com um índice parcial só nas reservas pendentes. E a consulta do
estado das salas comparava horas de forma que não aproveitava o índice da regra de sobreposições:
reescrita com intervalos, passou de 106 ms para 12 ms na própria base de dados. Os testes das
horas passaram a cobrir os dois lados de cada fronteira.

**3. Com 500 mil reservas apareceu um erro raro.** Em 9 pedidos de uma corrida, o PostgreSQL
detetou um bloqueio mútuo entre duas reservas sobrepostas a entrar ao mesmo tempo e abortou uma:
a API respondia 500 em vez de "sala ocupada". O resultado estava certo (ninguém ficou com a sala
duplicada), mas a resposta não. Passou a ser 409. Depois da correção: 0 erros em 240 rondas e em
mais 200 numa bateria extra com 10 e 20 pedidos simultâneos.

## O que não se corrigiu

- **As listas sem paginação** (utilizadores, reportes, todas as reservas) crescem de forma
  proporcional aos dados: com 50 mil utilizadores, a lista demora cerca de 1 s. Corrigir exige
  alterar a API e o frontend.
- **O calendário** passou a exigir uma janela de datas (no máximo 62 dias, fase 2), mas devolve
  todas as reservas dessa janela: nos dados sintéticos, um mês tem 250 mil. O frontend não o usa.
  O cenário "reservas de uma sala" também passou a pedir um só dia (antes, as próximas 50), por
  isso os números desse cenário não se comparam com os anteriores.
- **O dashboard** conta as reservas de todo o histórico: melhorou pouco e continua a crescer com os
  dados. Mudar isso é uma decisão de produto.
- **Um só processo da API**: o teto é de cerca de 200 pedidos por segundo nos pedidos leves.

## O assistente sob carga

`bench/run_assistant.sh <nome>` arranca a API real com um LLM falso e lento
([`fake_llm_app.py`](fake_llm_app.py): só troca o modelo, pela mesma dependência que os testes usam)
e mede, com 5, 15 e 30 conversas em simultâneo durante 20 s, se `GET /api/rooms` continua a
responder. Cada nível usa contas diferentes, para o limite de 20 mensagens por utilizador não
interferir. Resultados em `results/assistente/` e no README da raiz.

## Erros do próprio teste, corrigidos

- A primeira tentativa de medir foi descartada: um colapso deixava o servidor atolado e
  contaminava o cenário seguinte. Agora cada cenário reinicia a API.
- Os registos de atividade tinham quase todos a mesma hora exata, o que distorcia o dashboard.
  Corrigiu-se a criação dos dados e refez-se o "antes" do dashboard com o código antigo (a
  diferença foi pequena: 200 para 205 ms). Os restantes cenários não dependiam dessa hora.
- Uma bateria extra reutilizou, por engano, horários já ocupados e parecia falhar em 20 rondas;
  repetiu-se com horários novos.

## Como repetir

Precisa do PostgreSQL do Compose (`docker compose up -d db`). Usa uma base própria (`roomly_bench`,
recriada em cada nível) e uma API à parte na porta 18000; nunca toca na base de desenvolvimento.

```bash
cd backend
bench/run_level.sh 10000   1000   50   1000  10k     # reservas, utilizadores, salas, reportes, nome
bench/run_level.sh 100000  10000  200  10000 100k
bench/run_level.sh 500000  50000  500  50000 500k
uv run python -m bench.summary bench/results/depois   # resume uma pasta de resultados
uv run python -m bench.compare bench/results/antes bench/results/depois
```

Em cada nível, cada cenário corre com a API recém-arrancada e com carga crescente: 1, 5, 10, 25, 50,
75, 100 e 200 pedidos em simultâneo, 6 s por degrau. Pára o cenário quando há falhas (mais de 5%)
ou o p95 passa dos 5 s. A corrida de reservas envia 10, 50, 100 e 200 pedidos ao mesmo tempo para a
mesma sala e hora, 20 rondas cada. Desde que existem limites por utilizador (até 30 dias de
antecedência e 10 reservas ativas), a corrida usa a conta de administrador, que está isenta: o que se
mede é a regra da base de dados contra sobreposições, não esses limites. Os registos de erros do
servidor ficam em `results/logs/` (fora do git).

O "antes" corresponde ao código do commit `4ed7925`; o "depois", aos commits das três correções.

## Limitações

- **Uma só máquina:** o gerador de carga, a API e o PostgreSQL partilham o mesmo portátil (16
  processadores, 15 GB de memória, o PostgreSQL do Compose sem afinação). Os valores absolutos
  dependem dela; o que se compara é antes e depois, na mesma máquina.
- **Dados sintéticos e regulares:** reservas seguidas de 1 hora em cada sala, sem picos nem horas
  mortas; um sistema real teria padrões mais irregulares.
- **Um só processo da API**, como no Compose.
- Cada ponto é **uma só medição** de 6 s: não há repetições nem intervalos de confiança. Diferenças
  pequenas (por exemplo, 9 para 7 ms) estão ao nível do ruído.
- A corrida de reservas usa o mesmo utilizador em todos os pedidos; o bloqueio vem da base de dados
  e não depende de quem pede, mas não testa pedidos de contas diferentes.
- O "depois" dos pedidos de leitura foi medido antes da correção do erro 500 (que só afeta
  escritas); as corridas foram repetidas depois dela.
