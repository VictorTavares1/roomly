"""Peças partilhadas pelos conjuntos de evals: dados, estatística, resultados e relatório."""

import hashlib
import json
import math
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
LOCAL_TZ = ZoneInfo("Europe/Lisbon")
DATASETS = HERE / "datasets"
RESULTS = HERE / "results"

# "Agora" fixo, para as datas esperadas ("amanhã", "sexta") serem sempre as mesmas.
# Quarta-feira, 2 de dezembro de 2026, 10:00 em Lisboa.
EVAL_NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


def load_cases(name: str, split: str = "all") -> list[dict]:
    path = DATASETS / f"{name}.jsonl"
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [c for c in cases if split == "all" or c["split"] == split]


def dataset_hash(name: str) -> str:
    return hashlib.sha256((DATASETS / f"{name}.jsonl").read_bytes()).hexdigest()[:12]


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de confiança a 95% para uma proporção (Wilson): honesto com poucas amostras."""
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2)) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def rate(successes: int, total: int) -> dict:
    low, high = wilson(successes, total)
    return {
        "k": successes,
        "n": total,
        "pct": round(100 * successes / total, 1) if total else 0.0,
        "ci_low": round(100 * low, 1),
        "ci_high": round(100 * high, 1),
    }


def show(r: dict) -> str:
    return f"{r['pct']:.0f}% ({r['k']}/{r['n']}; IC95% {r['ci_low']:.0f}–{r['ci_high']:.0f}%)"


def git_state() -> str:
    def run(*args):
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, cwd=HERE
        ).stdout.strip()

    dirty = "+alterações por gravar" if run("status", "--porcelain", "--", ".") else ""
    return f"{run('rev-parse', '--short', 'HEAD')}{dirty}"


def save_result(suite: str, split: str, metrics: dict, cases: list[dict], meta: dict) -> Path:
    RESULTS.mkdir(exist_ok=True)
    payload = {
        "suite": suite,
        "split": split,
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "commit": git_state(),
        **meta,
        "metrics": metrics,
        "cases": cases,
    }
    path = RESULTS / f"{suite}_{split}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_summary()
    return path


def write_summary() -> None:
    """Junta o último resultado de cada conjunto num único relatório em Markdown."""
    lines = [
        "# Resultados dos evals",
        "",
        "Gerado por `python -m evals.run`. Os números entre parênteses são o intervalo de "
        "confiança a 95% (Wilson): com poucas perguntas, uma percentagem sozinha engana.",
        "",
    ]
    for path in sorted(RESULTS.glob("*_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        lines += [
            f"## {data['suite']} (perguntas `{data['split']}`)",
            "",
            f"- Data: {data['date']} · commit `{data['commit']}`",
            f"- Dados: `{data.get('dataset', data['suite'])}.jsonl` (hash `{data['dataset_hash']}`)"
            + (f" · modelo: `{data['llm_model']}`" if data.get("llm_model") else "")
            + (
                f" · embeddings: `{data['embedding_model']}`" if data.get("embedding_model") else ""
            ),
            "",
            "| Métrica | Resultado |",
            "|---|---|",
        ]
        for name, value in data["metrics"].items():
            lines.append(f"| {name} | {show(value) if isinstance(value, dict) else value} |")
        lines.append("")
    (RESULTS / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def ask_assistant(db, user, message: str, history, model, now) -> str:
    """O assistente como no servidor, mas com a sessão do eval e sem prazo por conversa.

    As ferramentas gravam na sessão do eval (os checks leem-na depois), e os evals esperam de
    propósito pelo limite de pedidos do Groq, por isso uma conversa pode durar minutos.
    """
    import math
    from contextlib import nullcontext

    from app.ai.actor import Actor
    from app.ai.agent import run_assistant

    actor = Actor(user.id, user.name)
    reply = run_assistant(lambda: nullcontext(db), actor, message, history, model, now, math.inf)
    return reply.text
