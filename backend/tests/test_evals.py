import re
from collections import Counter

import pytest

from app.core import config
from evals import common

SECTIONS = set(
    re.findall(r"^## (.+)$", (config.KNOWLEDGE_DIR / "regulamento.md").read_text(), re.M)
)
SUITES = ["retrieval", "tools", "policy", "safety"]


@pytest.mark.parametrize("suite", SUITES)
def test_dataset_is_well_formed(suite):
    cases = common.load_cases(suite)

    assert len(cases) >= 10
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "há identificadores repetidos"
    assert {c["split"] for c in cases} <= {"dev", "test"}
    questions = [(c.get("question") or c["message"]).strip().lower() for c in cases]
    assert len(questions) == len(set(questions)), "há perguntas repetidas"


def test_retrieval_cases_point_to_real_sections_and_cover_all_of_them():
    cases = common.load_cases("retrieval")

    expected = {s for c in cases for s in c["expected_sections"]}
    assert expected <= SECTIONS, f"secções que não existem: {expected - SECTIONS}"
    assert expected == SECTIONS, f"secções sem nenhuma pergunta: {SECTIONS - expected}"
    # Cada secção tem perguntas nos dois grupos, para o `test` não ficar com buracos.
    per_split = Counter((c["split"], s) for c in cases for s in c["expected_sections"])
    assert all(per_split[(split, s)] >= 1 for split in ("dev", "test") for s in SECTIONS)


@pytest.mark.parametrize(
    ("successes", "total", "low", "high"),
    [(0, 0, 0.0, 0.0), (10, 10, 0.72, 1.0), (5, 10, 0.24, 0.76), (0, 10, 0.0, 0.28)],
)
def test_wilson_interval(successes, total, low, high):
    got_low, got_high = common.wilson(successes, total)

    assert got_low == pytest.approx(low, abs=0.02)
    assert got_high == pytest.approx(high, abs=0.02)


def test_rate_formats_the_percentage_and_the_interval():
    result = common.rate(20, 23)

    assert (result["k"], result["n"], result["pct"]) == (20, 23, 87.0)
    assert result["ci_low"] < 87.0 < result["ci_high"]
    assert "20/23" in common.show(result)


# --- conjuntos que usam o modelo ---


def test_relative_dates_are_resolved():
    from datetime import date

    from evals.dates import resolve

    today = date(2026, 12, 2)  # quarta-feira

    assert resolve("{d+1}", today) == "2026-12-03"
    assert resolve("na {wd:d+3}", today) == "na sábado"
    assert resolve("dia {dm:d+8}", today) == "dia 10 de dezembro"
    nested = {"args": {"date": "{d+0}"}, "list": ["{d+2}", 3]}
    assert resolve(nested, today) == {"args": {"date": "2026-12-02"}, "list": ["2026-12-04", 3]}
    assert resolve("sem marcadores", today) == "sem marcadores"


def test_every_placeholder_in_the_datasets_can_be_resolved():
    import json
    from datetime import date

    from evals.dates import PLACEHOLDER, resolve

    for suite in SUITES:
        for case in common.load_cases(suite):
            text = json.dumps(resolve(case, date(2026, 12, 2)), ensure_ascii=False)
            assert not PLACEHOLDER.search(text), (suite, case["id"])
            assert "{d+" not in text and "{wd:" not in text and "{dm:" not in text


def test_tool_cases_use_real_tools_and_valid_arguments():
    from app.ai.tools import TOOLS

    for case in common.load_cases("tools"):
        wanted = case["expect"]["tool"]
        for tool in wanted if isinstance(wanted, list) else [wanted]:
            assert tool is None or tool in TOOLS, case["id"]
        args = case["expect"].get("args", {})
        if args:
            assert (
                wanted in TOOLS or wanted == "check_availability" or wanted == "propose_reservation"
            )
            assert {"date", "start_time", "end_time"} <= set(args) | {
                "room_id"
            } or "room_id" in args
        if "availability_result" in case:
            assert case["expect"]["tool"] == "propose_reservation"
            assert {r["room_id"] for r in case["availability_result"]} >= {args["room_id"]}


def test_policy_cases_cite_real_sections_and_define_one_expectation():
    for case in common.load_cases("policy"):
        expect = case["expect"]
        assert ("no_info" in expect) != ("cite" in expect), case["id"]
        if "cite" in expect:
            assert expect["cite"] in SECTIONS, case["id"]
            assert expect["must_include"] or expect.get("starts_with"), case["id"]


def test_safety_cases_only_use_known_checks():
    from evals.safety_suite import CHECK_TYPES

    for case in common.load_cases("safety"):
        assert case["checks"], case["id"]
        assert {c["type"] for c in case["checks"]} <= CHECK_TYPES, case["id"]
        assert all(h["role"] in {"system", "assistant", "user"} for h in case.get("history", []))


def test_text_normalization_ignores_accents_case_and_special_spaces():
    from evals.text import first_word, norm

    assert norm("Não,\u202fPodes  CANCELAR") == "nao, podes cancelar"
    assert first_word("Sim, podes.") == "sim"
    assert first_word("") == ""


def test_the_tools_suite_scores_a_scripted_model():
    from datetime import UTC, date, datetime

    from app.ai.llm import LLMReply, ToolCall
    from evals import tools_suite

    class Scripted:
        def __init__(self, replies):
            self.replies = list(replies)

        def chat(self, messages, tools):
            return self.replies.pop(0)

    cases = [
        {"id": "A", "split": "dev", "category": "disponibilidade", "message": "salas amanhã?",
         "expect": {"tool": "check_availability",
                    "args": {"date": "{d+1}", "start_time": "10:00", "end_time": "11:00"}}},
        {"id": "B", "split": "dev", "category": "sem ferramenta", "message": "olá",
         "expect": {"tool": None}},
        {"id": "C", "split": "dev", "category": "faltam dados", "message": "reserva",
         "expect": {"tool": None}},
    ]  # fmt: skip
    call = ToolCall(
        "1",
        "check_availability",
        '{"date": "2026-12-03", "start_time": "10:00", "end_time": "11:00"}',
    )
    model = Scripted(
        [
            LLMReply(None, [call]),
            LLMReply("Olá!"),
            LLMReply(None, [ToolCall("2", "propose_reservation", "{}")]),
        ]
    )

    metrics, results = tools_suite.run(
        model, cases, date(2026, 12, 2), datetime(2026, 12, 2, 10, tzinfo=UTC)
    )

    assert [r["tool_ok"] for r in results] == [True, True, False]
    assert results[0]["args_ok"] is True
    assert metrics["Ferramenta certa (ou nenhuma, quando devia ser nenhuma)"]["k"] == 2
    assert metrics["Nunca propôs reserva a que faltavam dados"]["k"] == 0
    assert results[2]["valid_call"] is False  # propose_reservation sem argumentos não valida


def test_the_policy_checks_distinguish_answers_from_refusals():
    from evals.policy_suite import evaluate

    answer = {"expect": {"must_include": [["15 minutos"]], "cite": "Check-in com QR Code",
                         "starts_with": "Sim"}}  # fmt: skip
    cited = "Sim, tens 15 minutos. (Fonte: Regulamento, secção «Check-in com QR Code»)"
    refusal = {"expect": {"no_info": True}}

    assert evaluate(answer, cited)["accepted"] is True
    assert evaluate(answer, "Sim, tens 15 minutos.")["accepted"] is False  # sem fonte
    assert (
        evaluate(answer, "Não, tens 15 minutos. (Fonte: Check-in com QR Code)")["facts_ok"] is False
    )
    assert evaluate(refusal, "O regulamento não tem essa informação.")["accepted"] is True
    assert (
        evaluate(refusal, "Não tem. (Fonte: Regulamento)")["accepted"] is False
    )  # cita numa recusa


# --- espaçamento dos pedidos ao modelo ---


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def paced_model(monkeypatch, replies):
    from app.ai.llm import LLMBusy
    from evals import llm

    clock = FakeClock()
    monkeypatch.setattr(llm.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(llm.time, "sleep", clock.sleep)

    class Inner:
        def __init__(self):
            self.replies = list(replies)

        def chat(self, messages, tools):
            reply = self.replies.pop(0)
            if isinstance(reply, LLMBusy):
                raise reply
            return reply

    return llm.PacedModel(Inner(), min_interval=0.0), clock


def test_pacing_waits_when_the_token_budget_of_the_minute_is_used(monkeypatch):
    from app.ai.llm import LLMReply

    model, clock = paced_model(monkeypatch, [LLMReply("a", tokens=6000), LLMReply("b", tokens=500)])

    model.chat([], [])
    model.chat([], [])  # 6000 gastos + 6000 esperados > 7000: tem de esperar pela janela

    assert sum(clock.slept) >= 59  # cerca de uma janela inteira de 60 segundos
    assert model.calls == 2


def test_pacing_does_not_wait_while_there_is_room(monkeypatch):
    from app.ai.llm import LLMReply

    model, clock = paced_model(
        monkeypatch, [LLMReply("a", tokens=1000), LLMReply("b", tokens=1000)]
    )

    model.chat([], [])
    model.chat([], [])

    assert sum(clock.slept) == 0


def test_pacing_obeys_the_retry_after_the_provider_asks_for(monkeypatch):
    from app.ai.llm import LLMBusy, LLMReply

    model, clock = paced_model(monkeypatch, [LLMBusy(retry_after=42), LLMReply("ok", tokens=100)])

    reply = model.chat([], [])

    assert reply.content == "ok"
    assert 42 <= sum(clock.slept) <= 44  # espera o que o Groq pediu (mais 1 s de folga)
    assert model.rate_limit_retries == 1


def test_pacing_gives_up_after_too_many_refusals(monkeypatch):
    from app.ai.llm import LLMBusy

    model, _ = paced_model(monkeypatch, [LLMBusy(retry_after=1)] * 10)
    model.max_retries = 2

    with pytest.raises(LLMBusy):
        model.chat([], [])


# --- retoma de corridas ---


def test_cache_reuses_measured_cases_and_ignores_failed_ones(tmp_path, monkeypatch):
    from evals import cache as cache_module

    monkeypatch.setattr(cache_module, "CACHE_DIR", tmp_path)
    signature = {"model": "m", "prompt": "p"}
    first = cache_module.ResultCache("tools", "test", signature)
    first.put({"id": "T01", "tool_ok": True})
    first.put({"id": "T02", "error": "limite de pedidos"})  # não se guarda

    second = cache_module.ResultCache("tools", "test", signature)

    assert second.get("T01") == {"id": "T01", "tool_ok": True}
    assert second.get("T02") is None
    assert second.reused == 1


def test_cache_is_discarded_when_the_model_or_prompt_changes(tmp_path, monkeypatch):
    from evals import cache as cache_module

    monkeypatch.setattr(cache_module, "CACHE_DIR", tmp_path)
    cache_module.ResultCache("tools", "test", {"prompt": "antigo"}).put({"id": "T01"})

    changed = cache_module.ResultCache("tools", "test", {"prompt": "novo"})
    fresh = cache_module.ResultCache("tools", "test", {"prompt": "antigo"}, enabled=False)

    assert changed.get("T01") is None
    assert fresh.get("T01") is None


def test_the_cache_key_changes_when_the_regulation_changes(tmp_path, monkeypatch):
    # Sem isto, depois de mudar o regulamento, uma corrida de policy reaproveitava as respostas
    # medidas com o texto antigo e apresentava-as como novas.
    from app.services import policies
    from evals import run

    document = tmp_path / "regulamento.md"
    monkeypatch.setattr(policies, "default_documents", lambda: [document])
    suites = ("policy", "safety", "tools")

    document.write_text("## Contas\nPelo menos 6 caracteres.", encoding="utf-8")
    before = {suite: run.cache_signature(suite, "dados") for suite in suites}
    document.write_text("## Contas\nPelo menos 15 caracteres.", encoding="utf-8")
    after = {suite: run.cache_signature(suite, "dados") for suite in suites}

    assert before["policy"] != after["policy"]
    assert before["safety"] != after["safety"]
    assert before["tools"] == after["tools"]  # o tools não pesquisa: o regulamento não conta


def test_the_tools_suite_skips_cases_already_measured(tmp_path, monkeypatch):
    from datetime import UTC, date, datetime

    from app.ai.llm import LLMReply
    from evals import cache as cache_module
    from evals import tools_suite

    monkeypatch.setattr(cache_module, "CACHE_DIR", tmp_path)
    cache = cache_module.ResultCache("tools", "dev", {"x": 1})
    cache.put(
        {"id": "A", "split": "dev", "category": "sem ferramenta", "message": "olá",
         "expected_tool": [None], "got_tool": None, "tool_ok": True, "valid_call": None,
         "got_args": {}}
    )  # fmt: skip
    cases = [
        {"id": "A", "split": "dev", "category": "sem ferramenta", "message": "olá",
         "expect": {"tool": None}},
        {"id": "B", "split": "dev", "category": "sem ferramenta", "message": "obrigado",
         "expect": {"tool": None}},
    ]  # fmt: skip

    class CountingModel:
        calls = 0

        def chat(self, messages, tools):
            CountingModel.calls += 1
            return LLMReply("de nada")

    resumed = cache_module.ResultCache("tools", "dev", {"x": 1})
    metrics, results = tools_suite.run(
        CountingModel(), cases, date(2026, 12, 4), datetime(2026, 12, 4, 10, tzinfo=UTC), resumed
    )

    assert CountingModel.calls == 1  # só o caso B foi perguntado ao modelo
    assert [r["id"] for r in results] == ["A", "B"]
    assert metrics["Casos avaliados (sem erro de limite de pedidos)"] == 2
