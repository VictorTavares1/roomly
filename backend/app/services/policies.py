"""Base de conhecimento: divide documentos em secções, guarda os vetores e pesquisa-os."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.ai.embeddings import Embedder
from app.core import config
from app.models.policy_chunk import PolicyChunk

MAX_WORDS = 220  # secções maiores são divididas por parágrafos


@dataclass
class Section:
    section: str
    text: str


@dataclass
class Hit:
    title: str
    section: str
    text: str
    relevance: float  # 1 = idêntico; valores baixos = pouco parecido


def split_markdown(markdown: str) -> tuple[str, list[Section]]:
    """Devolve o título (# ...) e as secções (## ...) do documento."""
    title_match = re.search(r"^# ([^\n]+)", markdown, re.M)
    title = title_match.group(1).strip() if title_match else "Documento"
    sections: list[Section] = []
    for match in re.finditer(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", markdown, re.S | re.M):
        name, body = match.group(1).strip(), match.group(2).strip()
        sections.extend(Section(name, part) for part in _split_long(body))
    return title, sections


def _split_long(body: str) -> list[str]:
    parts, current = [], []
    for paragraph in re.split(r"\n\s*\n", body):
        if current and len(" ".join(current + [paragraph]).split()) > MAX_WORDS:
            parts.append("\n\n".join(current))
            current = []
        current.append(paragraph)
    parts.append("\n\n".join(current))
    return [part for part in parts if part.strip()]


def _passage(section: Section) -> str:
    return f"{section.section}\n{section.text}"


def ingest(db: Session, embedder: Embedder, path: Path, model_name: str) -> int:
    """Guarda o documento. Devolve quantas secções gravou (0 se já estava atualizado)."""
    markdown = path.read_text(encoding="utf-8")
    document_hash = hashlib.sha256(f"{model_name}\n{markdown}".encode()).hexdigest()
    source = path.name

    stored = set(db.scalars(select(PolicyChunk.document_hash).where(PolicyChunk.source == source)))
    if stored == {document_hash}:
        return 0

    title, sections = split_markdown(markdown)
    vectors = embedder.embed_passages([_passage(s) for s in sections])
    db.execute(delete(PolicyChunk).where(PolicyChunk.source == source))
    db.add_all(
        PolicyChunk(
            source=source,
            title=title,
            section=section.section,
            position=position,
            content=section.text,
            document_hash=document_hash,
            embedding=vector,
        )
        for position, (section, vector) in enumerate(zip(sections, vectors, strict=True))
    )
    db.commit()
    return len(sections)


def search(db: Session, embedder: Embedder, question: str, k: int = 3) -> list[Hit]:
    """As k secções mais parecidas com a pergunta (distância de cosseno no pgvector)."""
    distance = PolicyChunk.embedding.cosine_distance(embedder.embed_query(question))
    rows = db.execute(
        select(PolicyChunk, distance.label("distance")).order_by(distance).limit(k)
    ).all()
    return [
        Hit(chunk.title, chunk.section, chunk.content, round(1 - dist, 2)) for chunk, dist in rows
    ]


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(PolicyChunk))


def default_documents() -> list[Path]:
    return sorted(config.KNOWLEDGE_DIR.glob("*.md"))
