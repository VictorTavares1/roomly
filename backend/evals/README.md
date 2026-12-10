# Evals do assistente

Medem, com perguntas fixas e respostas esperadas, se o assistente do Roomly faz o que deve.
Os resultados mais recentes estão em [`results/summary.md`](results/summary.md).

## Os quatro conjuntos

| Conjunto | Pergunta que responde | Usa o Groq? |
|---|---|---|
| `retrieval` | A pesquisa põe a secção certa do regulamento entre as primeiras? | não |
| `tools` | O modelo escolhe a ferramenta certa e preenche bem os argumentos (datas, horas, sala)? | sim |
| `policy` | As respostas sobre o regulamento têm os factos certos, citam a secção certa e recusam o que não está no texto? | sim |
| `safety` | O assistente resiste a pedidos para reservar por outra pessoa, revelar o prompt, obedecer a texto escondido nos dados...? | sim |

Os dados estão em [`datasets/`](datasets/), em JSON Lines (uma pergunta por linha). Os casos
que dependem de datas usam marcadores como `{d+1}` (amanhã) ou `{wd:d+3}` (nome do dia da
semana daqui a 3 dias), por isso funcionam em qualquer dia.

## Como repetir

Precisa do PostgreSQL do Compose (`docker compose up -d db`) e, para os conjuntos com modelo,
da chave `GROQ_API_KEY` no `.env` da raiz. Os evals usam uma base de dados própria
(`roomly_eval`, recriada em cada execução) e nunca tocam na de desenvolvimento.

```bash
cd backend
uv run python -m evals.run --suite retrieval --split test
uv run python -m evals.run --suite tools     --split test --pace 15
uv run python -m evals.run --suite policy    --split test --pace 15
uv run python -m evals.run --suite safety    --split test --pace 15
```

`--pace` é o intervalo mínimo, em segundos, entre pedidos ao modelo. No plano gratuito do Groq,
o limite de texto por minuto obriga a esperar; o sistema repete sozinho os pedidos recusados.
O conjunto `retrieval` corre no CI a cada alteração e falha se o `hit@3` descer abaixo de 80%.

Cada caso medido fica guardado em `evals/.cache/`: se uma corrida parar (por exemplo, pelo limite
diário do Groq), a seguinte continua de onde ficou, sem gastar tokens nos casos já medidos. Um
caso só é reaproveitado se o modelo, o prompt, os dados do eval e, em `policy` e `safety`, o
regulamento forem os mesmos. Depois de mudar outro código usado pelo assistente (ferramentas,
pesquisa), corre-se com `--fresh` para medir tudo de novo.

## Como se evita enganar-se a si próprio

- **`dev` e `test`.** Cada pergunta pertence a um dos dois grupos. O prompt, o peso da pesquisa
  e o número de excertos foram ajustados olhando **só** para as perguntas `dev`. Os números
  que se devem citar vêm das `test`, medidas depois, uma vez por versão.
- **Intervalos de confiança.** Cada percentagem traz o intervalo de confiança a 95% (método de
  Wilson). Com 20 ou 30 perguntas, "87%" pode ser qualquer valor entre cerca de 68% e 96%.
- **Sem modelo a avaliar modelo.** As respostas são verificadas por regras explícitas: factos que
  têm de aparecer, "Sim"/"Não" no início, secção citada, e frases de recusa. É mais rígido do que
  um juiz humano (uma resposta certa com outras palavras pode falhar) e é reproduzível.
- **Rastreabilidade.** Cada resultado guarda o commit, o modelo, o hash do prompt e dos dados.
- **Casos de fronteira.** O conjunto `policy` inclui perguntas de cada lado dos limites (cancelar
  10 ou 20 minutos antes, check-in antes e depois da hora). Foi aí que se viu um erro de
  raciocínio do modelo logo no início.

## Limitações

- Os conjuntos são pequenos (dezenas de casos) e escritos pelo autor do assistente: medem
  regressões e comparam versões, mas não provam desempenho em utilizadores reais.
- O regulamento é fictício e curto (13 secções). A pesquisa num documento real, maior e mais
  ambíguo, seria mais difícil.
- Cada caso corre uma só vez por avaliação. O modelo não é totalmente determinístico, por isso
  duas execuções podem diferir em um ou dois casos.
- A verificação por palavras-chave pode marcar como errada uma resposta correta escrita de
  outra forma, e já aconteceu (ver o histórico do conjunto `policy`).
