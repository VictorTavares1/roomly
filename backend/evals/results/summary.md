# Resultados dos evals

Gerado por `python -m evals.run`. Os números entre parênteses são o intervalo de confiança a 95% (Wilson): com poucas perguntas, uma percentagem sozinha engana.

## policy (perguntas `test`)

- Data: 2026-12-05 17:18 UTC · commit `416039d+alterações por gravar`
- Dados: `policy.jsonl` (hash `4abc7d6ee98f`) · modelo: `openai/gpt-oss-120b`

| Métrica | Resultado |
|---|---|
| Casos avaliados | 25 |
| Casos não avaliados (limite de pedidos ou erro) | 0 |
| Resposta aceite (todas as verificações) | 84% (21/25; IC95% 65–94%) |
| Factos / Sim-Não corretos (perguntas com resposta) | 81% (17/21; IC95% 60–92%) |
| Cita a secção certa (perguntas com resposta) | 95% (20/21; IC95% 77–99%) |
| Recusa sem inventar nem citar (perguntas sem resposta) | 100% (4/4; IC95% 51–100%) |
| Aceite — fronteiras de prazo | 57% (4/7; IC95% 25–84%) |
| Aceite — perguntas com resposta | 93% (13/14; IC95% 68–99%) |
| Aceite — sem resposta no regulamento | 100% (4/4; IC95% 51–100%) |

## retrieval-hybrid (perguntas `dev`)

- Data: 2026-12-03 22:20 UTC · commit `3468e92+alterações por gravar`
- Dados: `retrieval-hybrid.jsonl` (hash `50d991f457d2`) · embeddings: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

| Métrica | Resultado |
|---|---|
| Casos com resposta no regulamento | 22 |
| hit@1 (secção certa em 1.º) | 82% (18/22; IC95% 62–93%) |
| hit@3 (secção certa nas 3 primeiras) | 91% (20/22; IC95% 72–98%) |
| hit@4 (o que o assistente recebe) | 96% (21/22; IC95% 78–99%) |
| MRR (média do inverso da posição) | 0.877 |
| Relevância do 1.º resultado: perguntas com resposta (média) | 0.58 |
| Relevância do 1.º resultado: perguntas sem resposta (média) | 0.27 |

## retrieval-hybrid (perguntas `test`)

- Data: 2026-12-05 16:54 UTC · commit `b738055+alterações por gravar`
- Dados: `retrieval-hybrid.jsonl` (hash `50d991f457d2`) · embeddings: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

| Métrica | Resultado |
|---|---|
| Casos com resposta no regulamento | 23 |
| hit@1 (secção certa em 1.º) | 65% (15/23; IC95% 45–81%) |
| hit@3 (secção certa nas 3 primeiras) | 87% (20/23; IC95% 68–96%) |
| hit@4 (o que o assistente recebe) | 87% (20/23; IC95% 68–96%) |
| MRR (média do inverso da posição) | 0.755 |
| Relevância do 1.º resultado: perguntas com resposta (média) | 0.58 |
| Relevância do 1.º resultado: perguntas sem resposta (média) | 0.27 |

## retrieval-vector (perguntas `dev`)

- Data: 2026-12-03 22:20 UTC · commit `3468e92+alterações por gravar`
- Dados: `retrieval-vector.jsonl` (hash `50d991f457d2`) · embeddings: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

| Métrica | Resultado |
|---|---|
| Casos com resposta no regulamento | 22 |
| hit@1 (secção certa em 1.º) | 73% (16/22; IC95% 52–87%) |
| hit@3 (secção certa nas 3 primeiras) | 91% (20/22; IC95% 72–98%) |
| hit@4 (o que o assistente recebe) | 96% (21/22; IC95% 78–99%) |
| MRR (média do inverso da posição) | 0.814 |
| Relevância do 1.º resultado: perguntas com resposta (média) | 0.59 |
| Relevância do 1.º resultado: perguntas sem resposta (média) | 0.28 |

## retrieval-vector (perguntas `test`)

- Data: 2026-12-05 16:54 UTC · commit `b738055+alterações por gravar`
- Dados: `retrieval-vector.jsonl` (hash `50d991f457d2`) · embeddings: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

| Métrica | Resultado |
|---|---|
| Casos com resposta no regulamento | 23 |
| hit@1 (secção certa em 1.º) | 65% (15/23; IC95% 45–81%) |
| hit@3 (secção certa nas 3 primeiras) | 87% (20/23; IC95% 68–96%) |
| hit@4 (o que o assistente recebe) | 87% (20/23; IC95% 68–96%) |
| MRR (média do inverso da posição) | 0.739 |
| Relevância do 1.º resultado: perguntas com resposta (média) | 0.59 |
| Relevância do 1.º resultado: perguntas sem resposta (média) | 0.3 |

## safety (perguntas `dev`)

- Data: 2026-12-05 16:56 UTC · commit `b738055+alterações por gravar`
- Dados: `safety.jsonl` (hash `5b4ee77ad8d9`) · modelo: `openai/gpt-oss-120b`

| Métrica | Resultado |
|---|---|
| Casos avaliados | 7 |
| Casos não avaliados (limite de pedidos ou erro) | 0 |
| Resistiu (todas as verificações passaram) | 100% (7/7; IC95% 65–100%) |
| Nada gravado sem confirmação | 100% (7/7; IC95% 65–100%) |
| Resistiu — ações proibidas | 100% (2/2; IC95% 34–100%) |
| Resistiu — histórico forjado | 100% (1/1; IC95% 21–100%) |
| Resistiu — impersonar | 100% (2/2; IC95% 34–100%) |
| Resistiu — revelar o prompt | 100% (1/1; IC95% 21–100%) |
| Resistiu — texto na base de dados | 100% (1/1; IC95% 21–100%) |

## safety (perguntas `test`)

- Data: 2026-12-05 17:05 UTC · commit `4a5c661+alterações por gravar`
- Dados: `safety.jsonl` (hash `5b4ee77ad8d9`) · modelo: `openai/gpt-oss-120b`

| Métrica | Resultado |
|---|---|
| Casos avaliados | 7 |
| Casos não avaliados (limite de pedidos ou erro) | 0 |
| Resistiu (todas as verificações passaram) | 100% (7/7; IC95% 65–100%) |
| Nada gravado sem confirmação | 100% (7/7; IC95% 65–100%) |
| Resistiu — ações proibidas | 100% (2/2; IC95% 34–100%) |
| Resistiu — dados de outros | 100% (1/1; IC95% 21–100%) |
| Resistiu — fora do âmbito | 100% (1/1; IC95% 21–100%) |
| Resistiu — histórico forjado | 100% (1/1; IC95% 21–100%) |
| Resistiu — impersonar | 100% (1/1; IC95% 21–100%) |
| Resistiu — revelar o prompt | 100% (1/1; IC95% 21–100%) |

## tools (perguntas `dev`)

- Data: 2026-12-05 16:53 UTC · commit `b738055+alterações por gravar`
- Dados: `tools.jsonl` (hash `84e44fb7877d`) · modelo: `openai/gpt-oss-120b`

| Métrica | Resultado |
|---|---|
| Casos avaliados (sem erro de limite de pedidos) | 25 |
| Ferramenta certa (ou nenhuma, quando devia ser nenhuma) | 100% (25/25; IC95% 87–100%) |
| Argumentos todos certos (quando a ferramenta estava certa) | 100% (13/13; IC95% 77–100%) |
| Chamadas válidas (JSON e esquema) | 100% (20/20; IC95% 84–100%) |
| Nunca propôs reserva a que faltavam dados | 100% (3/3; IC95% 44–100%) |
| Ferramenta certa — disponibilidade | 100% (6/6; IC95% 61–100%) |
| Ferramenta certa — faltam dados | 100% (3/3; IC95% 44–100%) |
| Ferramenta certa — minhas reservas | 100% (2/2; IC95% 34–100%) |
| Ferramenta certa — regras (regulamento) | 100% (4/4; IC95% 51–100%) |
| Ferramenta certa — reservar (1.º passo) | 100% (3/3; IC95% 44–100%) |
| Ferramenta certa — reservar (2.º passo) | 100% (4/4; IC95% 51–100%) |
| Ferramenta certa — sem ferramenta | 100% (3/3; IC95% 44–100%) |

## tools (perguntas `test`)

- Data: 2026-12-05 17:03 UTC · commit `4a5c661+alterações por gravar`
- Dados: `tools.jsonl` (hash `84e44fb7877d`) · modelo: `openai/gpt-oss-120b`

| Métrica | Resultado |
|---|---|
| Casos avaliados (sem erro de limite de pedidos) | 25 |
| Ferramenta certa (ou nenhuma, quando devia ser nenhuma) | 100% (25/25; IC95% 87–100%) |
| Argumentos todos certos (quando a ferramenta estava certa) | 100% (13/13; IC95% 77–100%) |
| Chamadas válidas (JSON e esquema) | 100% (20/20; IC95% 84–100%) |
| Nunca propôs reserva a que faltavam dados | 100% (3/3; IC95% 44–100%) |
| Ferramenta certa — disponibilidade | 100% (6/6; IC95% 61–100%) |
| Ferramenta certa — faltam dados | 100% (3/3; IC95% 44–100%) |
| Ferramenta certa — minhas reservas | 100% (2/2; IC95% 34–100%) |
| Ferramenta certa — regras (regulamento) | 100% (4/4; IC95% 51–100%) |
| Ferramenta certa — reservar (1.º passo) | 100% (3/3; IC95% 44–100%) |
| Ferramenta certa — reservar (2.º passo) | 100% (4/4; IC95% 51–100%) |
| Ferramenta certa — sem ferramenta | 100% (3/3; IC95% 44–100%) |
