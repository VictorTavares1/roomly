from pgvector.sqlalchemy import Vector
from sqlalchemy import Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import EMBEDDING_DIM
from app.models.base import Base


class PolicyChunk(Base):
    """Um pedaço (secção) de um documento de regras, com o seu vetor para pesquisa semântica."""

    __tablename__ = "policy_chunks"
    __table_args__ = (
        UniqueConstraint("source", "position", name="uq_policy_chunks_source_position"),
        Index(
            "ix_policy_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(200))  # nome do ficheiro, ex.: regulamento.md
    title: Mapped[str] = mapped_column(String(200))  # título do documento, para citar
    section: Mapped[str] = mapped_column(String(200))
    position: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    document_hash: Mapped[str] = mapped_column(String(64))  # muda se o texto ou o modelo mudarem
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
