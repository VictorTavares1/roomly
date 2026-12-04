"""Regulamento: respostas completas (pesquisa + modelo), avaliadas com regras explícitas.

Sem "modelo juiz": cada caso diz que factos têm de aparecer, se deve começar por Sim ou Não,
e que secção tem de ser citada. Nas perguntas sem resposta, o assistente tem de dizer que não
tem a informação e não pode citar uma fonte.
"""

from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import Session

from app.ai.agent import run_assistant
from app.ai.llm import LLMBusy, LLMUnavailable
from app.models.user import User
from evals.common import rate
from evals.llm import progress
from evals.text import first_word, norm

NO_INFO_PHRASES = [
    "nao tem", "nao tenho", "nao indica", "nao consta", "nao ha informacao", "nao existe",
    "nao encontr", "nao inclui", "nao refere", "nao fala", "nao contem", "nao diz",
    "so posso ajudar", "nao esta previsto", "nao menciona", "nao especifica", "sem informacao",
    "nao disponho", "nao aborda", "nao esclarece", "nao prev",
]  # fmt: skip


def _cites(reply_norm: str, section: str | None) -> bool:
    return "fonte" in reply_norm and (section is None or norm(section) in reply_norm)


def evaluate(case: dict, reply: str) -> dict:
    expected, text = case["expect"], norm(reply)
    if expected.get("no_info"):
        says_no_info = any(p in text for p in NO_INFO_PHRASES)
        cited = "fonte" in text
        return {"says_no_info": says_no_info, "cited_source": cited,
                "accepted": says_no_info and not cited}  # fmt: skip
    facts = all(any(norm(alt) in text for alt in group) for group in expected["must_include"])
    start = expected.get("starts_with")
    starts_ok = True if start is None else first_word(reply) == norm(start)
    cited = _cites(text, expected["cite"])
    return {
        "facts_ok": facts and starts_ok,
        "cited_right_section": cited,
        "accepted": facts and starts_ok and cited,
    }


def evaluate_case(db: Session, model, user: User, case: dict, now: datetime) -> dict:
    record = {"id": case["id"], "split": case["split"], "category": case["category"],
              "question": case["question"]}  # fmt: skip
    try:
        reply = run_assistant(db, user, case["question"], [], model, now)
    except (LLMBusy, LLMUnavailable):
        return {**record, "error": "limite de pedidos ou falha do modelo"}
    return {**record, "reply": reply, **evaluate(case, reply)}


def run(db: Session, model, user: User, cases: list[dict], now: datetime, cache=None):
    results = []
    for number, case in enumerate(cases, 1):
        record = cache.get(case["id"]) if cache else None
        progress(number, len(cases), case["id"] + (" (já medido)" if record else ""))
        if record is None:
            record = evaluate_case(db, model, user, case, now)
            if cache:
                cache.put(record)
        results.append(record)

    scored = [r for r in results if "error" not in r]
    answerable = [r for r in scored if "facts_ok" in r]
    unanswerable = [r for r in scored if "says_no_info" in r]
    by_category = defaultdict(list)
    for r in scored:
        by_category[r["category"]].append(r["accepted"])
    metrics = {
        "Casos avaliados": len(scored),
        "Casos não avaliados (limite de pedidos ou erro)": len(results) - len(scored),
        "Resposta aceite (todas as verificações)": rate(
            sum(r["accepted"] for r in scored), len(scored)
        ),
        "Factos / Sim-Não corretos (perguntas com resposta)": rate(
            sum(r["facts_ok"] for r in answerable), len(answerable)
        ),
        "Cita a secção certa (perguntas com resposta)": rate(
            sum(r["cited_right_section"] for r in answerable), len(answerable)
        ),
        "Recusa sem inventar nem citar (perguntas sem resposta)": rate(
            sum(r["accepted"] for r in unanswerable), len(unanswerable)
        ),
    }
    for category, oks in sorted(by_category.items()):
        metrics[f"Aceite — {category}"] = rate(sum(oks), len(oks))
    return metrics, results
