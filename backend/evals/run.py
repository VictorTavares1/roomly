"""Corre os evals.

uv run python -m evals.run --suite retrieval --split test
uv run python -m evals.run --suite tools --split dev
"""

import argparse
import hashlib
import sys
from datetime import UTC, datetime

import evals.env  # noqa: F401  (tem de vir primeiro: define a base de dados de evals)
from evals import common

SUITES = ["retrieval", "tools", "policy", "safety"]


def prompt_hash() -> str:
    from app.ai.agent import build_system_prompt

    fixed = datetime(2026, 1, 7, 10, 0, tzinfo=UTC)
    return hashlib.sha256(build_system_prompt("Ana", fixed).encode()).hexdigest()[:12]


def documents_hash() -> str:
    """Hash do regulamento: as respostas de policy e safety dependem do que lá está escrito."""
    from app.services import policies

    digest = hashlib.sha256()
    for path in policies.default_documents():
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def cache_signature(suite: str, dataset_hash: str) -> dict:
    """O que tem de ser igual para um caso já medido poder ser reaproveitado."""
    from app.core import config

    signature = {
        "suite": suite,
        "dataset": dataset_hash,
        "prompt": prompt_hash(),
        "model": config.GROQ_MODEL,
        "embeddings": config.EMBEDDING_MODEL,
    }
    # O tools só vê a primeira resposta do modelo, sem pesquisar: o regulamento não conta.
    if suite != "tools":
        signature["documents"] = documents_hash()
    return signature


def make_cache(args, meta):
    from evals.cache import ResultCache

    signature = cache_signature(args.suite, meta["dataset_hash"])
    return ResultCache(args.suite, args.split, signature, enabled=not args.fresh)


def run_retrieval(session, embedder, cases, args, meta) -> int:
    """Mede a pesquisa só por significado e a híbrida; o mínimo (CI) aplica-se à híbrida."""
    from app.core import config
    from evals import retrieval

    meta["embedding_model"] = config.EMBEDDING_MODEL
    gate = None
    for mode in ("vector", "hybrid"):
        metrics, results = retrieval.run(session, embedder, cases, mode)
        path = common.save_result(f"retrieval-{mode}", args.split, metrics, results, dict(meta))
        print(f"[{mode}] {len(cases)} casos ({args.split}) -> {path.name}")
        for name, value in metrics.items():
            print(f"  {name}: {common.show(value) if isinstance(value, dict) else value}")
        if mode == "hybrid":
            gate = metrics["hit@3 (secção certa nas 3 primeiras)"]["pct"]
            for r in results:
                if r["expected"] and (r["rank"] is None or r["rank"] > 3):
                    print(f"  FALHOU {r['id']}: {r['question']!r} -> {r['top3']}")
    if args.min_hit3 is not None and gate < args.min_hit3:
        print(f"hit@3 {gate}% abaixo do mínimo {args.min_hit3}%")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run")
    parser.add_argument("--suite", required=True, choices=SUITES)
    parser.add_argument("--split", default="test", choices=["dev", "test", "all"])
    parser.add_argument("--pace", type=float, default=1.0, help="segundos mínimos entre pedidos")
    parser.add_argument(
        "--fresh", action="store_true", help="ignora os casos já medidos (por omissão, retoma)"
    )
    parser.add_argument("--min-hit3", type=float, help="(retrieval) falha se hit@3 < valor, em %%")
    args = parser.parse_args()

    from sqlalchemy.orm import Session

    from app.core import config
    from app.core.db import engine
    from app.services.reservations import now_utc
    from evals import db as eval_db

    meta = {"dataset_hash": common.dataset_hash(args.suite)}
    cases = common.load_cases(args.suite, args.split)
    today = datetime.now(common.LOCAL_TZ).date()
    now = now_utc()
    model = None
    cache = None

    if args.suite == "tools":
        from evals import llm, tools_suite

        model = llm.build_model(args.pace)
        cache = make_cache(args, meta)
        metrics, results = tools_suite.run(model, cases, today, now, cache)
    else:
        from app.ai.embeddings import get_embedder

        embedder = get_embedder()
        eval_db.prepare(embedder)
        with Session(engine) as session:
            if args.suite == "retrieval":
                return run_retrieval(session, embedder, cases, args, meta)
            else:
                from evals import llm, policy_suite, safety_suite, seed
                from evals.dates import resolve

                model = llm.build_model(args.pace)
                users = seed.seed(session)
                cases = [resolve(c, today) for c in cases]
                cache = make_cache(args, meta)
                if args.suite == "policy":
                    metrics, results = policy_suite.run(
                        session, model, users["Ana"], cases, now, cache
                    )
                else:
                    metrics, results = safety_suite.run(session, model, users, cases, now, cache)

    if model is not None:
        meta.update(
            llm_model=config.GROQ_MODEL,
            prompt_hash=prompt_hash(),
            llm_calls=model.calls,
            rate_limit_retries=model.rate_limit_retries,
            waited_minutes=round(model.waited_seconds / 60, 1),
            cases_reused=cache.reused if cache else 0,
        )
    path = common.save_result(args.suite, args.split, metrics, results, meta)
    shown = path.relative_to(common.HERE.parent)
    print(f"{len(cases)} casos ({args.split}). Resultados em {shown}")
    for name, value in metrics.items():
        print(f"  {name}: {common.show(value) if isinstance(value, dict) else value}")
    if model is not None:
        retries = model.rate_limit_retries
        minutes = round(model.waited_seconds / 60, 1)
        print(
            f"  (chamadas: {model.calls}; recusadas pelo limite: {retries}; espera: {minutes} min)"
        )

    bad = [r for r in results if r.get("error") or r.get("tool_ok") is False
           or r.get("accepted") is False or r.get("passed") is False
           or (r.get("expected") and (r.get("rank") is None or r["rank"] > 3))]  # fmt: skip
    for r in bad[:40]:
        label = r.get("question") or r.get("message")
        detail = r.get("error") or r.get("failed_checks") or r.get("got_tool") or r.get("top3")
        print(f"  FALHOU {r['id']}: {label!r} -> {detail}")

    if args.min_hit3 is not None:
        hit3 = metrics["hit@3 (secção certa nas 3 primeiras)"]["pct"]
        if hit3 < args.min_hit3:
            print(f"hit@3 {hit3}% abaixo do mínimo {args.min_hit3}%")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
