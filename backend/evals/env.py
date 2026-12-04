"""Importar antes de qualquer módulo de `app`: aponta tudo para a base de dados de evals."""

import os
from pathlib import Path

from dotenv import load_dotenv

# A chave do Groq vem do .env da raiz do projeto (ignorado pelo git); nunca é escrita nem mostrada.
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

EVAL_DATABASE_URL = os.getenv(
    "EVAL_DATABASE_URL",
    "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly_eval",
)
os.environ["DATABASE_URL"] = EVAL_DATABASE_URL
