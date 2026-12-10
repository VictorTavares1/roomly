FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"
# O modelo de embeddings é descarregado na construção da imagem, para o arranque não depender da internet.
ENV EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
    MODEL_CACHE_DIR=/app/models \
    HF_HUB_DISABLE_XET=1
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBEDDING_MODEL'], cache_dir=os.environ['MODEL_CACHE_DIR'])"
# A API corre sem privilégios de root. O código, as dependências e o modelo ficam do root (ela só
# os lê); só a pasta dos uploads é dela. A cache do Hugging Face cria um ficheiro só para o dono
# (600): passa a ser legível, sem mexer nos outros ficheiros (não duplica o modelo na imagem).
RUN useradd --uid 10001 --no-log-init --create-home --shell /usr/sbin/nologin roomly \
    && mkdir -p /app/uploads \
    && chown roomly:roomly /app/uploads \
    && find /app/models -type f ! -perm -o=r -exec chmod o+r {} +
COPY alembic.ini ./
COPY alembic ./alembic
COPY knowledge ./knowledge
COPY app ./app
USER roomly
# O Docker marca o contentor como "healthy" quando a API responde em /health.
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "2"]
