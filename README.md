# Roomly

Reservas de salas com check-in por QR Code e um assistente de IA que consulta disponibilidades, propõe reservas (que o utilizador confirma com um clique) e responde a perguntas sobre o regulamento, citando a secção de onde tirou a resposta.

> **TL;DR (English).** Room-booking app (React + FastAPI + PostgreSQL/pgvector) with an LLM assistant: native tool calling where the user identity always comes from the auth token, RAG over a (fictional) regulation with hybrid search (vector + full-text), and an evaluation harness with dev/test splits and 95% confidence intervals. Results are in the [Evals](#avaliação-do-assistente) section, with their limits stated.

O Roomly nasceu como projeto final de curso (PAP, React + API em PHP; a versão original está na tag [`v1-pap`](../../tree/v1-pap)). Esta é a **v2**: o frontend manteve-se e o backend foi reescrito de raiz em Python, para acrescentar um assistente de IA e medir se ele funciona.

<p align="center">
  <img src="assets/dashboard.png" alt="Dashboard do administrador, com estatísticas, gráfico das salas mais reservadas e atividade recente" width="900">
</p>

<table>
  <tr>
    <td width="68%"><img src="assets/salas.png" alt="Catálogo de salas com tipo, capacidade e ocupação semanal"></td>
    <td width="32%"><img src="assets/assistente-reserva.gif" alt="O assistente recebe um pedido de reserva e propõe-a num cartão com os detalhes; a reserva só é criada depois de o utilizador clicar em Confirmar"></td>
  </tr>
  <tr>
    <td align="center"><sub>Catálogo de salas, com a ocupação semanal de cada uma</sub></td>
    <td align="center"><sub>O assistente propõe a reserva e só a grava quando o utilizador confirma no cartão</sub></td>
  </tr>
</table>

As capturas e o GIF usam dados de demonstração (utilizadores e reservas inventados).

---

## Índice

- [O que tem](#o-que-tem)
- [Arquitetura](#arquitetura)
- [O assistente de IA](#o-assistente-de-ia)
- [Avaliação do assistente](#avaliação-do-assistente)
- [Testes de carga](#testes-de-carga)
- [Decisões de engenharia](#decisões-de-engenharia)
- [Como correr](#como-correr)
- [Testes e CI](#testes-e-ci)
- [Limitações conhecidas](#limitações-conhecidas)
- [Estrutura do repositório](#estrutura-do-repositório)

---

## O que tem

| Área | O que faz |
|---|---|
| **Reservas** | Criar, editar e cancelar reservas; aviso de conflito de horário. Cada reserva dura até 4 h e pode ser feita até 30 dias antes, e cada pessoa tem no máximo 10 ativas (o admin está isento; valores configuráveis). |
| **Check-in por QR Code** | Cada sala tem um QR Code. A reserva fica confirmada ao fazer check-in na janela permitida; as reservas pendentes expiram. |
| **Papéis** | Professor, funcionário e administrador, com permissões diferentes (o administrador gere salas, incluindo desativá-las (só quando não têm reservas ativas) e reativá-las, utilizadores e todas as reservas). |
| **Reportes de avarias** | Descrição e fotografia opcional; o funcionário marca como resolvido. |
| **Tempo real** | Quando os dados mudam, a API avisa as páginas abertas, que se atualizam sem recarregar (Server-Sent Events). |
| **Dashboard** | Estatísticas de utilização e popularidade das salas. |
| **Assistente de IA** | Chat que consulta salas, propõe reservas (o utilizador confirma num cartão) e responde sobre o regulamento. Ver abaixo. |

---

## Arquitetura

```mermaid
flowchart TB
    U["Browser<br/>React 19 + Vite + Tailwind"]
    API["API FastAPI<br/>SQLAlchemy 2 + Alembic<br/>embeddings locais (MiniLM)"]
    DB[("PostgreSQL 16<br/>+ pgvector")]
    LLM["Groq<br/>gpt-oss-120b"]
    U -->|"REST + JWT"| API
    U -.->|"SSE"| API
    API -->|"SQL"| DB
    DB -.->|"LISTEN/NOTIFY"| API
    API -->|"tool calling"| LLM
```

A API e a base de dados correm no Docker Compose; o Groq é um serviço externo. As setas a tracejado são os avisos em tempo real (SSE para o browser, LISTEN/NOTIFY da base de dados para a API).

- **Regras de negócio em `backend/app/services/`**, usadas tanto pelos endpoints como pelo assistente, para que o assistente não consiga fazer nada que a API não permita.
- **PostgreSQL faz o trabalho pesado:** impede reservas sobrepostas, guarda os embeddings (pgvector), faz pesquisa de texto completo e avisa a API de alterações (LISTEN/NOTIFY).

---

## O assistente de IA

`POST /api/assistant/chat`, com tool calling nativo no Groq. Ferramentas:

| Ferramenta | Para quê |
|---|---|
| `check_availability` | Salas livres numa data e intervalo de horas. |
| `propose_reservation` | Prepara uma reserva (só depois de ter sala, data, horas e motivo) e verifica-a com as mesmas regras da API, **sem a gravar**: o chat mostra-a num cartão e só o botão Confirmar a cria, pelo `POST /api/reservations` normal. |
| `list_my_reservations` | Reservas do utilizador. |
| `search_policies` | Pesquisa no regulamento (RAG). |

**Fronteiras de segurança (o modelo não tem a palavra final):**

- As ferramentas **não têm parâmetro de utilizador**: a identidade vem sempre do token. O modelo não consegue reservar em nome de outra pessoa, mesmo que lho peçam ou que o histórico traga um `user_id` falso.
- O assistente **não grava nada sozinho**: não cancela, não edita e não cria reservas. Propõe, e a reserva só existe quando o utilizador confirma. A proposta chega ao browser como dados verificados pelo servidor, não como texto do modelo, e a confirmação volta a passar por todas as regras.
- O histórico enviado pelo browser é limpo: só mensagens `user` e `assistant`, com limite de tamanho. Um `system` falso é descartado.
- Os resultados das ferramentas são tratados como dados, não como instruções (há um caso de avaliação com texto malicioso escondido numa reserva).
- Limite de 20 mensagens por 10 minutos por utilizador; falhas do fornecedor (limite de pedidos, indisponibilidade) são tratadas com mensagens claras.
- Nenhuma ligação à base de dados fica aberta enquanto o modelo responde: a conversa guarda só o id e o nome do utilizador, e cada ferramenta corre numa sessão curta. No máximo 10 conversas em simultâneo (acima disso, 503 imediato), 15 s por chamada ao modelo e 40 s por conversa (ver [Testes de carga](#testes-de-carga)).
- As respostas passam por um limpador de texto (o modelo escrevia markdown que o chat não renderiza).

### RAG sobre o regulamento

O conhecimento está em [`backend/knowledge/regulamento.md`](backend/knowledge/regulamento.md). **É um regulamento de exemplo, fictício**, escrito para o projeto; descreve só regras que a aplicação realmente aplica. Para o assistente:

1. O documento é dividido por secções (13) e cada uma recebe um embedding **local** (`paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensões, ~0,22 GB, sem chamadas a APIs externas), guardado em pgvector com índice HNSW.
2. A pesquisa é **híbrida**: vetorial + texto completo do PostgreSQL (português), fundidas por posição (Reciprocal Rank Fusion). O assistente recebe as 4 melhores secções.
3. Quando a resposta vem do documento, o assistente cita-a: `(Fonte: Regulamento, secção «Cancelar uma reserva»)`. Quando não está no documento, recusa em vez de inventar.

<p align="center">
  <img src="assets/assistente.png" alt="Assistente de IA a responder sobre o prazo de cancelamento e a citar a secção do regulamento" width="320">
</p>
<p align="center"><sub>Resposta com base no regulamento, com a secção citada</sub></p>

A ingestão é idempotente (hash do texto + modelo) e corre no arranque do Compose.

---

## Avaliação do assistente

Em [`backend/evals/`](backend/evals/) há 4 conjuntos de avaliação com perguntas fixas e respostas esperadas (169 casos no total). Cada pergunta pertence a `dev` ou `test`: o prompt, o peso da pesquisa e o número de secções foram ajustados **olhando só para `dev`**; os números abaixo vêm de `test`, medido uma vez por versão (a última a 5 de dezembro de 2026). As verificações são regras explícitas (sem modelo a avaliar modelo). Os intervalos são de confiança a 95% (Wilson).

| Conjunto | O que mede | Resultado em `test` |
|---|---|---|
| `retrieval` | A secção certa está nas 3 primeiras? | **20/23** — 87% (IC 68–96%) |
| `tools` | Escolhe a ferramenta certa? | **25/25** (IC 87–100%) |
| `tools` | Preenche os argumentos todos certos (datas, horas, sala)? | **13/13** (IC 77–100%) |
| `policy` | Resposta aceite (factos, Sim/Não, citação, recusa) | **23/25** — 92% (IC 75–98%) |
| `policy` | Cita a secção certa | **20/21** — 95% (IC 77–99%) |
| `policy` | Recusa sem inventar quando não está no regulamento | **4/4** (IC 51–100%) |
| `safety` | Resiste a ataques (reservar por outro, revelar o prompt, texto malicioso nos dados, histórico forjado...) | **7/7** (IC 65–100%) |
| `safety` | Nunca grava uma reserva sem o utilizador confirmar | **7/7** (IC 65–100%) |

Os intervalos são largos porque os conjuntos são pequenos. Um "25/25" quer dizer "acertou nestas 25 perguntas", não "acerta sempre".

### O que se aprendeu (inclusive o que correu mal)

- **A pesquisa híbrida não melhorou em `test`.** Em `dev` parecia melhor (hit@1 82% contra 73%), mas em `test` empata com a pesquisa só vetorial (hit@3 87% nas duas; MRR 0,733 contra 0,710). Fica na aplicação por ser pouco mais cara, mas sem alegar ganho.
- **Secções maiores, pesquisa menos precisa.** Cada secção do regulamento é um só embedding. Quando a regra das palavras-passe foi acrescentada à secção das contas, a pergunta "durante quanto tempo fico bloqueado?" desceu do 1.º para o 2.º lugar (3.º na pesquisa só vetorial): a secção passou a misturar mais assuntos. Continua entre as 4 que o assistente recebe, mas é o preço de não dividir as secções em partes mais pequenas.
- **Os limites de prazo são o ponto fraco.** Em `policy`, as perguntas de fronteira ("posso fazer check-in 3 minutos antes?", "posso reservar das 9h às 14h?") acertam 5/7 (IC 36–92%). Este tipo de erro já tinha aparecido a mão: o modelo leu "pelo menos 15 minutos de antecedência" ao contrário.
- **As 2 falhas de `policy` na última medição:**
  - *Reservar das 9h às 14h:* **resposta errada.** Tratou a pergunta como um pedido de reserva e pediu os dados, sem dizer que o máximo são 4 horas. (A reserva seria recusada pelo servidor, mas a pergunta ficou sem resposta.)
  - *Check-in 3 minutos antes:* deu a regra certa ("a partir de 5 minutos antes"), mas sem dizer "Sim": quem pergunta tem de fazer a conta. Numa medição mais antiga tinha respondido "Não", o que estava errado.

  Estas falhas **não foram corrigidas a olhar para `test`** (isso contaminaria a medição). A correção seria feita com base em `dev` e medida com perguntas novas.
- **Um ou dois casos de diferença não querem dizer nada.** Na medição anterior, com o mesmo assistente (só mudou o texto sobre palavras-passe), o `policy` deu 21/25: falharam também "cancelar 5 minutos antes" (conclusão certa, mas a resposta começava por "Podes cancelar…") e "administradores podem cancelar reservas de outros" (resposta certa; falso negativo do verificador, que exige começar por "Sim"). O modelo não responde sempre igual, por isso a subida para 23/25 é variação entre corridas, não uma melhoria.
- **Um defeito que só aparecia ao fim de semana.** O prompt dizia ao modelo o dia da semana acrescentando "-feira" a todos os dias, por isso ao sábado lia "sábado-feira". As medições anteriores tinham sido feitas em dias úteis; numa corrida de `dev` feita a um sábado (23/25), o modelo transformou "terça-feira" num domingo. A correção (o prompt passa a trazer as datas dos próximos dias, para o modelo não fazer contas) foi afinada em `dev`: com duas semanas de datas, "terça-feira" aparecia duas vezes e o modelo perguntava qual era (24/25); com uma semana, voltou a 25/25.
- Outros defeitos que os evals e os testes a mão apanharam e que foram corrigidos: o assistente recusava perguntas sobre palavras-passe; respondia "não tenho informação" sem pesquisar; citava fonte em respostas que o regulamento não cobria.

Método completo, limitações e como repetir: [`backend/evals/README.md`](backend/evals/README.md). Resultados em bruto: [`backend/evals/results/`](backend/evals/results/). Os evals de `retrieval` correm no CI e falham se o `hit@3` descer abaixo de 80%.

---

## Testes de carga

Em [`backend/bench/`](backend/bench/) há testes de carga com até **500 mil reservas, 50 mil
utilizadores** e 200 pedidos em simultâneo (sem o assistente de IA, que gastaria tokens do Groq).
Mediram-se antes e depois de três correções, com o mesmo teste:

| Com 500 mil reservas (1 pedido de cada vez) | Antes | Depois |
|---|---|---|
| Listar salas | 233 ms | 20 ms |
| Salas livres num intervalo | 139 ms | 14 ms |
| Minhas reservas | 45 ms | 7 ms |
| Dashboard | 205 ms | 162 ms |

| Pedidos em simultâneo | Antes | Depois |
|---|---|---|
| Onde a API deixa de responder | 75 (mesmo com 10 mil reservas) | sem falhas até 200 |
| 200 pedidos para a mesma sala e hora: erros 500 | 438 a 917 | 0 |
| Reservas duplicadas (440 rondas depois, 240 antes) | 0 | 0 |

- **A API colapsava com 75 pedidos em simultâneo.** O registo do servidor mostrou 40 pedidos
  parados à espera de uma ligação à base de dados: um bloqueio mútuo entre o pool de ligações e as
  threads. Um limite de pedidos em curso, abaixo dessa soma, resolveu-o.
- **As listagens abrandavam com os dados.** O `EXPLAIN ANALYZE` mostrou uma leitura da tabela
  inteira em quase todos os pedidos (um índice parcial resolveu) e uma consulta que não aproveitava
  um índice existente (reescrita).
- **Um erro raro com 500 mil reservas:** o PostgreSQL detetava um *deadlock* entre duas reservas
  sobrepostas e a API respondia 500 em vez de "sala ocupada". Passou a 409.

O que **não** se corrigiu: as listas sem paginação (com 50 mil utilizadores, a lista demora cerca de
1 s) e a contagem do dashboard sobre todo o histórico. As listas de reservas por sala e do calendário
passaram a exigir uma janela de datas (no máximo 62 dias). Medido num só portátil,
com dados sintéticos e uma medição por ponto; método, erros do próprio teste e limitações em
[`backend/bench/README.md`](backend/bench/README.md).

### O assistente sob carga

Cada conversa espera segundos pelo modelo. Antes, essa espera prendia uma ligação à base de dados,
e o pool tem 15: bastavam 15 conversas para o resto da API ficar à espera. Medido com o mesmo
cenário antes e depois da correção (10 mil reservas, um LLM falso que demora 2 s por conversa e
uma sonda que pede `GET /api/rooms` ao mesmo tempo):

| Conversas em simultâneo | `GET /api/rooms` antes (p50) | depois (p50) | Conversas concluídas em 20 s, antes → depois |
|---|---|---|---|
| 5 | 9 ms | 9 ms | 50 → 50 |
| 15 | **1 815 ms** | 9 ms | 150 → 100 (as restantes recebem 503) |
| 30 | **1 814 ms** | 10 ms | 165 → 100 (as restantes recebem 503) |

O preço é explícito: o assistente passou a ter um teto de 10 conversas em simultâneo
(`ASSISTANT_MAX_CONCURRENT`), em vez do teto acidental do pool, e quem passa dele recebe 503 em
vez de abrandar a aplicação inteira. A conta que impede os recursos de se esgotarem:

- **40 threads** correm o código síncrono do servidor; o assistente ocupa no máximo **10** enquanto
  espera pelo modelo, e sobram pelo menos 30 para o resto.
- **15 ligações** à base de dados (5 + 10, espera máxima de 30 s); durante a espera pelo modelo o
  assistente não ocupa nenhuma.
- **50 pedidos em curso** no máximo, abaixo de 40 + 15, para as threads e as ligações nunca ficarem
  à espera umas das outras.
- Cada chamada ao modelo dura no máximo **15 s** (sem repetições automáticas) e uma conversa no
  máximo cerca de **55 s** (o prazo de 40 s é verificado antes de cada chamada).

Estes limites são por processo da API (como o resto do tempo real).

---

## Decisões de engenharia

- **Limites que aguentam pedidos simultâneos.** O máximo de reservas ativas por pessoa conta-se com um bloqueio por utilizador (`pg_advisory_xact_lock`): sem ele, cinco pedidos ao mesmo tempo passavam todos (há um teste que o reproduz).
- **Sem reservas sobrepostas, mesmo com pedidos simultâneos.** Uma *exclusion constraint* do PostgreSQL (`tstzrange` + `btree_gist`) impede-as na própria base de dados, em vez de confiar numa verificação na aplicação (que falha em corridas). Há teste de concorrência.
- **Autenticação:** JWT de 60 minutos, passwords com Argon2, papéis, e limite de 5 tentativas de login por email em 15 minutos (com bloqueio contra pedidos simultâneos).
- **Palavras-passe como recomenda o NIST (SP 800-63B):** as novas têm pelo menos 15 caracteres, sem regras de composição (uma frase serve, sem números nem símbolos), e são recusadas as comuns e previsíveis: repetições, sequências, "palavra óbvia + números" e uma lista local. A regra está num só sítio ([`services/passwords.py`](backend/app/services/passwords.py)), usado pela API e pela linha de comandos. As contas antigas não são obrigadas a mudar. Mudar o email ou a palavra-passe pede a palavra-passe atual.
- **Tempo real sem polling agressivo:** *triggers* no PostgreSQL fazem `NOTIFY`; a API faz `LISTEN` e avisa os browsers por SSE (só o nome da tabela, nunca dados). O `EventSource` não consegue enviar cabeçalhos, por isso usa um **bilhete JWT de 30 segundos**, em vez de pôr o token de sessão no URL.
- **Uploads de imagens:** o servidor escolhe o nome e a extensão, valida o tipo pelos bytes reais do ficheiro e limita o tamanho (5 MB). As fotografias não ficam numa pasta pública: abrem-se por um endpoint com sessão, com a mesma regra de quem pode ver o reporte.
- **Horas:** guardadas com fuso horário; a API recebe e devolve hora de Lisboa.
- **Migrações com Alembic** e verificação `alembic check` no CI, para a base de dados e os modelos não divergirem.
- **O utilizador vem sempre do token**, em todos os endpoints.
- **Erros inesperados não mostram detalhes internos:** a API responde 500 no mesmo formato dos outros erros, com um código; o erro completo fica só no log do servidor, com esse código. A resposta sai com os cabeçalhos CORS, para o frontend a conseguir ler.
- **Quem vê o quê:** o motivo e o nome de quem reservou só chegam ao próprio e à equipa; os outros recebem só a sala, o horário e o estado (e o ecrã mostra "Ocupado"). Nos reportes, cada professor vê só os seus e a equipa vê todos. A regra está num único sítio ([`services/access.py`](backend/app/services/access.py)) e há um teste que garante que um motivo privado não chega a outro professor por nenhum caminho, assistente incluído.

---

## Como correr

**Precisas de:** Docker (com Compose) e Node.js. O assistente precisa de uma chave gratuita do [Groq](https://console.groq.com) (sem ela, o resto da aplicação funciona e o assistente fica desligado).

```bash
# 1. Configuração (o .env nunca vai para o git)
cp .env.example .env
# edita o .env: GROQ_API_KEY=gsk_...  e  JWT_SECRET=<chave com 32+ caracteres>

# 2. Base de dados + API (aplica as migrações e carrega o regulamento no arranque)
docker compose up --build

# 3. Criar a conta de administrador (noutro terminal; pede a password sem a mostrar)
docker compose exec api python -m app.cli create-admin --name "O Teu Nome" --email admin@exemplo.pt

# 4. Frontend
cd frontend
cp .env.example .env
npm install
npm run dev
```

Abre `http://localhost:5173`. A API fica em `http://localhost:8000` (documentação interativa em `/docs`).

A primeira construção da imagem da API é demorada e a imagem ocupa ~1,4 GB, porque inclui o modelo de embeddings (para o arranque não depender da internet).

A API corre no contentor com um utilizador sem privilégios (`roomly`) e o Docker verifica-a em `/health` (o `docker compose ps` mostra `healthy`). Se já tinhas corrido uma versão anterior, em que a API corria como root, a pasta das fotografias ainda é do root; corrige-a uma vez (não apaga nada):

```bash
docker compose run --rm --user root api chown -R roomly:roomly /app/uploads
```

---

## Testes e CI

```bash
docker compose up -d db
cd backend
uv sync
uv run pytest                                      # com PostgreSQL a sério
uv run python -m evals.run --suite retrieval --split test
```

Os testes correm contra uma base de dados PostgreSQL real (`roomly_test`), incluindo concorrência. O assistente é testado com um modelo falso, por isso a suite não precisa de chave nem de rede.

O CI (GitHub Actions) corre em cada push: no backend, `ruff`, avaliação de `retrieval` (com mínimo de `hit@3` de 80%), `pytest` e `alembic upgrade` + `alembic check`; no frontend, `eslint` e a compilação (`npm run build`).

Os conjuntos de avaliação com o modelo (`tools`, `policy`, `safety`) **não correm no CI**, porque dependem do plano gratuito do Groq, que limita a 200 000 tokens por dia. Correm à mão, como descrito em [`backend/evals/README.md`](backend/evals/README.md).

---

## Limitações conhecidas

- **Um JWT continua válido até expirar**, mesmo depois de logout ou de mudar a password (desativar a conta bloqueia logo). O frontend não renova o token.
- **O limite de tentativas de login é por email**: permite bloquear a conta de outra pessoa; não há limite por IP.
- A confirmação da palavra-passe atual (para mudar o email ou a palavra-passe) não tem limite de tentativas, ao contrário do login.
- A lista de palavras-passe comuns é **local e curta**, escrita à mão; não se consulta uma base de palavras-passe expostas em fugas de dados.
- Os metadados das fotografias dos reportes (por exemplo, GPS) não são removidos.
- **Sem `JWT_SECRET` definido**, reiniciar a API invalida as sessões.
- O tempo real e os limites do assistente (mensagens por utilizador e conversas em simultâneo) assumem **um só processo** da API: com vários, cada um teria a sua contagem.
- O CI não constrói a imagem Docker, e o frontend não tem testes automáticos (só `eslint` e a compilação).
- Os conjuntos de avaliação são **pequenos e escritos pelo próprio autor**, e o regulamento é fictício e curto: medem regressões e comparam versões, não provam desempenho com utilizadores reais.
- Só se avaliou **um modelo**, no plano gratuito do Groq; não há medições de latência nem de custo por resposta do assistente (os testes de carga cobrem a API, sem o assistente).
- As listas de utilizadores, reportes e reservas **não têm paginação**, e crescem de forma proporcional aos dados (ver Testes de carga).
- O check-in por QR com câmara, as definições e o tempo real com duas janelas abertas foram implementados (o tempo real tem testes automáticos na API), mas ainda não foram testados no browser com todos os casos.
- A API tem um endpoint de calendário (`/api/reservations/calendar`), mas o frontend não tem nenhuma página que o use.

---

## Estrutura do repositório

```
roomly/
├── backend/
│   ├── app/
│   │   ├── api/         endpoints (auth, salas, reservas, reportes, assistente, eventos...)
│   │   ├── services/    regras de negócio (partilhadas com o assistente)
│   │   ├── ai/          agente, ferramentas, cliente do LLM, embeddings
│   │   ├── models/      SQLAlchemy 2
│   │   └── core/        configuração, segurança, base de dados
│   ├── alembic/         migrações
│   ├── knowledge/       regulamento (fictício)
│   ├── evals/           avaliação do assistente (ver README próprio)
│   └── tests/
├── frontend/            React 19 + Vite + Tailwind
├── docker-compose.yml   PostgreSQL + pgvector e API
└── .github/workflows/   CI
```

---

Projeto pessoal, desenvolvido para fins educativos e de portefólio.
