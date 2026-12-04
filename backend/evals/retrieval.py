"""Pesquisa: a secção certa do regulamento aparece nos primeiros resultados?"""

from statistics import mean

from sqlalchemy.orm import Session

from app.services import policies
from evals.common import rate


def run(db: Session, embedder, cases: list[dict], mode: str = "hybrid") -> tuple[dict, list[dict]]:
    results, reciprocal = [], []
    for case in cases:
        hits = policies.search(db, embedder, case["question"], k=5, mode=mode)
        ranked = [hit.section for hit in hits]
        rank = next((i for i, s in enumerate(ranked, 1) if s in case["expected_sections"]), None)
        results.append(
            {
                "id": case["id"],
                "split": case["split"],
                "question": case["question"],
                "expected": case["expected_sections"],
                "top3": ranked[:3],
                "top1_relevance": hits[0].relevance if hits else None,
                "rank": rank,
            }
        )
        if case["expected_sections"]:
            reciprocal.append(1 / rank if rank else 0.0)

    scored = [r for r in results if r["expected"]]
    negatives = [r for r in results if not r["expected"]]
    metrics = {
        "Casos com resposta no regulamento": len(scored),
        "hit@1 (secção certa em 1.º)": rate(sum(r["rank"] == 1 for r in scored), len(scored)),
        "hit@3 (secção certa nas 3 primeiras)": rate(
            sum(r["rank"] is not None and r["rank"] <= 3 for r in scored), len(scored)
        ),
        "hit@4 (o que o assistente recebe)": rate(
            sum(r["rank"] is not None and r["rank"] <= 4 for r in scored), len(scored)
        ),
        "MRR (média do inverso da posição)": round(mean(reciprocal), 3) if reciprocal else 0.0,
        "Relevância do 1.º resultado: perguntas com resposta (média)": round(
            mean(r["top1_relevance"] for r in scored), 2
        ),
        "Relevância do 1.º resultado: perguntas sem resposta (média)": round(
            mean(r["top1_relevance"] for r in negatives), 2
        )
        if negatives
        else "n/a",
    }
    return metrics, results
