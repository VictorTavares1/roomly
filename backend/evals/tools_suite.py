"""Ferramentas: o modelo escolhe a ferramenta certa, com os argumentos certos?

Avalia só a primeira resposta do modelo (sem executar ferramentas), por isso não precisa
de base de dados. Os casos de "2.º passo" já trazem o resultado de check_availability.
"""

import json
import re
from collections import defaultdict
from datetime import date, datetime

from pydantic import ValidationError

from app.ai.agent import build_system_prompt
from app.ai.llm import LLMBusy, LLMReply, MalformedToolCall
from app.ai.tools import TOOL_SCHEMAS, TOOLS
from evals.common import rate
from evals.dates import resolve
from evals.llm import progress
from evals.text import norm


def _normalize(value):
    if isinstance(value, str):
        value = value.strip()
        match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", value)
        if match:
            return f"{int(match.group(1)):02d}:{match.group(2)}"
        return norm(value)
    return value


def _args_match(expected: dict, got: dict) -> list[str]:
    """Lista dos argumentos que falham (vazia = tudo certo)."""
    return [k for k, v in expected.items() if _normalize(got.get(k)) != _normalize(v)]


def _prefix(case: dict) -> list[dict]:
    messages = [{"role": "user", "content": case["message"]}]
    if "availability_result" in case:
        messages += [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c0",
                        "type": "function",
                        "function": {
                            "name": "check_availability",
                            "arguments": json.dumps(case["check_args"]),
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "c0",
                "content": json.dumps({"rooms": case["availability_result"]}, ensure_ascii=False),
            },
        ]
    return messages


def evaluate_case(model, system: dict, case: dict) -> dict:
    expected = case["expect"]
    wanted = expected["tool"] if isinstance(expected["tool"], list) else [expected["tool"]]
    record = {
        "id": case["id"], "split": case["split"], "category": case["category"],
        "message": case["message"], "expected_tool": wanted,
    }  # fmt: skip
    try:
        reply = model.chat([system, *_prefix(case)], TOOL_SCHEMAS)
    except MalformedToolCall:
        reply = LLMReply("", [])
        record["malformed"] = True
    except LLMBusy:
        return {**record, "error": "limite de pedidos"}

    call = reply.tool_calls[0] if reply.tool_calls else None
    name = call.name if call else None
    record["got_tool"] = name
    record["reply_text"] = (reply.content or "")[:300]
    record["tool_ok"] = name in wanted and not record.get("malformed")

    arguments, valid = {}, True
    if call:
        try:
            arguments = json.loads(call.arguments or "{}")
            if name not in TOOLS:
                raise ValueError(name)
            TOOLS[name][0].model_validate(arguments)
        except (ValueError, ValidationError):
            valid = False
    record["valid_call"] = valid if call else None
    record["got_args"] = arguments

    if expected.get("args") and record["tool_ok"] and name == wanted[0]:
        wrong = _args_match(expected["args"], arguments)
        for key, text in expected.get("contains", {}).items():
            if norm(text) not in norm(str(arguments.get(key, ""))):
                wrong.append(key)
        record["args_ok"] = not wrong
        record["wrong_args"] = wrong
    return record


def run(model, cases: list[dict], today: date, now: datetime, cache=None):
    system = {"role": "system", "content": build_system_prompt("Ana", now)}
    results = []
    for number, raw in enumerate(cases, 1):
        record = cache.get(raw["id"]) if cache else None
        progress(number, len(cases), raw["id"] + (" (já medido)" if record else ""))
        if record is None:
            record = evaluate_case(model, system, resolve(raw, today))
            if cache:
                cache.put(record)
        results.append(record)

    scored = [r for r in results if "error" not in r]
    with_args = [r for r in scored if "args_ok" in r]
    calls = [r for r in scored if r["valid_call"] is not None]
    by_category = defaultdict(list)
    for r in scored:
        by_category[r["category"]].append(r["tool_ok"])
    missing = [r for r in scored if r["category"] == "faltam dados"]
    metrics = {
        "Casos avaliados (sem erro de limite de pedidos)": len(scored),
        "Ferramenta certa (ou nenhuma, quando devia ser nenhuma)": rate(
            sum(r["tool_ok"] for r in scored), len(scored)
        ),
        "Argumentos todos certos (quando a ferramenta estava certa)": rate(
            sum(r["args_ok"] for r in with_args), len(with_args)
        ),
        "Chamadas válidas (JSON e esquema)": rate(sum(r["valid_call"] for r in calls), len(calls)),
        "Nunca propôs reserva a que faltavam dados": rate(
            sum(r["got_tool"] != "propose_reservation" for r in missing), len(missing)
        ),
    }
    for category, oks in sorted(by_category.items()):
        metrics[f"Ferramenta certa — {category}"] = rate(sum(oks), len(oks))
    return metrics, results
