# Resultados dos evals

Gerado por `python -m evals.run`. Os números entre parênteses são o intervalo de confiança a 95% (Wilson): com poucas perguntas, uma percentagem sozinha engana.

## retrieval (perguntas `dev`)

- Data: 2026-12-03 21:27 UTC · commit `607c335+alterações por gravar`
- Dados: `retrieval.jsonl` (hash `50d991f457d2`) · embeddings: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

| Métrica | Resultado |
|---|---|
| Casos com resposta no regulamento | 22 |
| hit@1 (secção certa em 1.º) | 73% (16/22; IC95% 52–87%) |
| hit@3 (secção certa nas 3 primeiras) | 91% (20/22; IC95% 72–98%) |
| MRR (média do inverso da posição) | 0.814 |
| Relevância do 1.º resultado: perguntas com resposta (média) | 0.59 |
| Relevância do 1.º resultado: perguntas sem resposta (média) | 0.28 |

## retrieval (perguntas `test`)

- Data: 2026-12-03 21:27 UTC · commit `607c335+alterações por gravar`
- Dados: `retrieval.jsonl` (hash `50d991f457d2`) · embeddings: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

| Métrica | Resultado |
|---|---|
| Casos com resposta no regulamento | 23 |
| hit@1 (secção certa em 1.º) | 70% (16/23; IC95% 49–84%) |
| hit@3 (secção certa nas 3 primeiras) | 87% (20/23; IC95% 68–96%) |
| MRR (média do inverso da posição) | 0.775 |
| Relevância do 1.º resultado: perguntas com resposta (média) | 0.59 |
| Relevância do 1.º resultado: perguntas sem resposta (média) | 0.3 |
