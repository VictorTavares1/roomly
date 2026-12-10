"""Configuração lida de variáveis de ambiente."""

import logging
import os
import secrets
from pathlib import Path

logger = logging.getLogger(__name__)

# HS256 pede uma chave com pelo menos 32 bytes.
MIN_SECRET_BYTES = 32


def load_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        # Nunca há uma chave fixa no código: o repositório é público.
        logger.warning(
            "JWT_SECRET não definido: a usar uma chave temporária. "
            "As sessões deixam de ser válidas quando a API reiniciar."
        )
        return secrets.token_urlsafe(48)
    if len(secret.encode()) < MIN_SECRET_BYTES:
        raise RuntimeError(f"JWT_SECRET tem de ter pelo menos {MIN_SECRET_BYTES} bytes.")
    return secret


JWT_SECRET = load_jwt_secret()
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "60"))
# Embeddings locais e multilingues (ONNX, sem GPU). 384 dimensões; a escolha está medida no README.
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
EMBEDDING_DIM = 384
MODEL_CACHE_DIR = Path(os.getenv("MODEL_CACHE_DIR", "models")).resolve()
KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads")).resolve()
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

# Assistente. Cada conversa ocupa uma thread enquanto espera pelo modelo (segundos), por isso o
# número de conversas em curso é limitado: acima disto, 503 em vez de esperar. A conta com as
# threads e as ligações à base de dados está no README ("Limites do assistente").
ASSISTANT_MAX_CONCURRENT = int(os.getenv("ASSISTANT_MAX_CONCURRENT", "10"))
# Tempo máximo de cada chamada ao modelo e de uma conversa inteira (vários passos).
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "15"))
ASSISTANT_DEADLINE_SECONDS = float(os.getenv("ASSISTANT_DEADLINE_SECONDS", "40"))

# Limites de reserva (o administrador está isento). Estão descritos no regulamento.
RESERVATION_MAX_HOURS = float(os.getenv("RESERVATION_MAX_HOURS", "4"))
RESERVATION_MAX_DAYS_AHEAD = int(os.getenv("RESERVATION_MAX_DAYS_AHEAD", "30"))
RESERVATION_MAX_ACTIVE = int(os.getenv("RESERVATION_MAX_ACTIVE", "10"))
