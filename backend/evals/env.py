"""Importar antes de qualquer módulo de `app`: aponta tudo para a base de dados de evals."""

import os

EVAL_DATABASE_URL = os.getenv(
    "EVAL_DATABASE_URL",
    "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly_eval",
)
os.environ["DATABASE_URL"] = EVAL_DATABASE_URL
