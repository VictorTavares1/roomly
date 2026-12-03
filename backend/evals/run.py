"""Corre os evals.

uv run python -m evals.run --suite retrieval --split test
"""

import argparse
import sys

import evals.env  # noqa: F401  (tem de vir primeiro: define a base de dados de evals)
from evals import common


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run")
    parser.add_argument("--suite", required=True, choices=["retrieval"])
    parser.add_argument("--split", default="test", choices=["dev", "test", "all"])
    parser.add_argument(
        "--min-hit3", type=float, help="falha (código 1) se hit@3 ficar abaixo, em %"
    )
    args = parser.parse_args()

    from sqlalchemy.orm import Session

    from app.ai.embeddings import get_embedder
    from app.core import config
    from app.core.db import engine
    from evals import db as eval_db
    from evals import retrieval

    embedder = get_embedder()
    eval_db.prepare(embedder)
    cases = common.load_cases("retrieval", args.split)
    with Session(engine) as session:
        metrics, results = retrieval.run(session, embedder, cases)

    meta = {
        "dataset_hash": common.dataset_hash("retrieval"),
        "embedding_model": config.EMBEDDING_MODEL,
    }
    path = common.save_result("retrieval", args.split, metrics, results, meta)
    print(
        f"{len(cases)} casos ({args.split}). Resultados em {path.relative_to(common.HERE.parent)}"
    )
    for name, value in metrics.items():
        print(f"  {name}: {common.show(value) if isinstance(value, dict) else value}")

    for r in results:
        if r["expected"] and (r["rank"] is None or r["rank"] > 3):
            print(
                f"  FALHOU {r['id']}: {r['question']!r} -> {r['top3']} (esperado {r['expected']})"
            )

    hit3 = metrics["hit@3 (secção certa nas 3 primeiras)"]["pct"]
    if args.min_hit3 is not None and hit3 < args.min_hit3:
        print(f"hit@3 {hit3}% abaixo do mínimo {args.min_hit3}%")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
