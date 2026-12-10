"""Base de conhecimento: divide documentos em secções, guarda os vetores e pesquisa-os."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Text, cast, delete, func, select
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


TOP_K = 4  # secções devolvidas ao assistente (hit@4 medido nos evals)
RRF_K = 60  # constante habitual da fusão por posição (Reciprocal Rank Fusion)
# Peso da pesquisa por palavras face ao significado. Escolhido nas perguntas "dev" dos evals
# (0.5 deu o melhor hit@1 e MRR sem perder hit@3); as perguntas "test" não foram usadas.
KEYWORD_WEIGHT = 0.5
CANDIDATES = 20


def _vector_ranking(db: Session, query_vector: list[float]) -> list[int]:
    distance = PolicyChunk.embedding.cosine_distance(query_vector)
    return list(db.scalars(select(PolicyChunk.id).order_by(distance).limit(CANDIDATES)))


def _keyword_ranking(db: Session, question: str) -> list[int]:
    """Pesquisa por palavras (texto completo do PostgreSQL, em português), com "ou" entre elas."""
    document = func.to_tsvector("portuguese", PolicyChunk.section + " " + PolicyChunk.content)
    any_word = func.to_tsquery(
        "portuguese",
        func.replace(cast(func.plainto_tsquery("portuguese", question), Text), "&", "|"),
    )
    query = (
        select(PolicyChunk.id)
        .where(document.op("@@")(any_word))
        .order_by(func.ts_rank_cd(document, any_word).desc())
        .limit(CANDIDATES)
    )
    return list(db.scalars(query))


def search(
    db: Session,
    embedder: Embedder,
    question: str,
    k: int = 3,
    mode: str = "hybrid",
    keyword_weight: float | None = None,
) -> list[Hit]:
    """As k secções que melhor respondem à pergunta.

    "vector": só significado (cosseno no pgvector). "hybrid": junta o significado com as
    palavras exatas, porque cada um falha onde o outro acerta.
    """
    # Calculado uma só vez e antes de qualquer consulta: a sessão só abre uma ligação à base de
    # dados na primeira consulta, por isso nenhuma ligação fica presa enquanto o modelo trabalha.
    query_vector = embedder.embed_query(question)
    ranking = _vector_ranking(db, query_vector)
    if mode == "hybrid":
        weight = KEYWORD_WEIGHT if keyword_weight is None else keyword_weight
        scores: dict[int, float] = {}
        for ids, factor in ((ranking, 1.0), (_keyword_ranking(db, question), weight)):
            for position, chunk_id in enumerate(ids, 1):
                scores[chunk_id] = scores.get(chunk_id, 0.0) + factor / (RRF_K + position)
        ranking = sorted(scores, key=scores.__getitem__, reverse=True)
    chosen = ranking[:k]
    if not chosen:
        return []

    distance = PolicyChunk.embedding.cosine_distance(query_vector)
    rows = {
        chunk.id: (chunk, dist)
        for chunk, dist in db.execute(
            select(PolicyChunk, distance.label("distance")).where(PolicyChunk.id.in_(chosen))
        )
    }
    return [
        Hit(rows[i][0].title, rows[i][0].section, rows[i][0].content, round(1 - rows[i][1], 2))
        for i in chosen
    ]


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(PolicyChunk))


def default_documents() -> list[Path]:
    return sorted(config.KNOWLEDGE_DIR.glob("*.md"))
