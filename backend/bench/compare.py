"""Compara duas pastas de resultados (antes e depois) em Markdown.

Uso: uv run python -m bench.compare bench/results/antes bench/results/depois
"""

import json
import sys
from pathlib import Path

LEVELS = ("10k", "100k", "500k")
UNPAGINATED = {"todas_as_reservas", "utilizadores", "reportes", "calendario_mes"}
NAMES = {
    "salas": "Listar salas",
    "disponibilidade": "Salas livres num intervalo",
    "dashboard": "Dashboard",
    "minhas_reservas": "Minhas reservas",
    "reservas_da_sala": "Reservas de uma sala",
    "calendario_mes": "Calendário do mês",
    "utilizadores": "Listar utilizadores (sem paginação)",
    "reportes": "Listar reportes (sem paginação)",
    "todas_as_reservas": "Todas as reservas (sem paginação)",
}


def load(folder: Path, kind: str, label: str):
    path = folder / f"{kind}_{label}.json"
    return json.loads(path.read_text())["resultados"] if path.exists() else None


def at(levels: list[dict], concurrency: int) -> dict | None:
    return next((x for x in levels if x["concorrencia"] == concurrency), None)


def ms(value: float) -> str:
    return f"{value:.0f} ms" if value < 1000 else f"{value / 1000:.1f} s"


def factor(before: float, after: float) -> str:
    ratio = before / after
    return (
        f"{ratio:.1f}×" if ratio >= 1.15 else ("igual" if ratio > 0.87 else f"{ratio:.1f}× (pior)")
    )


def main(before_dir: Path, after_dir: Path) -> None:
    before = {lv: load(before_dir, "ramp", lv) for lv in LEVELS}
    after = {lv: load(after_dir, "ramp", lv) for lv in LEVELS}
    names = [n for n in NAMES if n in before["10k"]]

    print("# Antes e depois\n")
    print("## Tempo de resposta (mediana), com 1 pedido de cada vez\n")
    print("| Cenário | 10 mil | 100 mil | 500 mil | Ganho a 500 mil |")
    print("|---|---|---|---|---|")
    for name in names:
        cells, last = [], None
        for lv in LEVELS:
            b, a = at(before[lv].get(name, []), 1), at(after[lv].get(name, []), 1)
            cells.append(f"{ms(b['p50_ms'])} → {ms(a['p50_ms'])}" if b and a else "-")
            last = (b, a)
        gain = factor(last[0]["p50_ms"], last[1]["p50_ms"]) if all(last) else "-"
        print(f"| {NAMES[name]} | " + " | ".join(cells) + f" | {gain} |")

    print("\n## Pedidos por segundo com 50 em simultâneo (cenários paginados)\n")
    print("| Cenário | 10 mil | 100 mil | 500 mil |")
    print("|---|---|---|---|")
    for name in names:
        if name in UNPAGINATED:
            continue
        cells = []
        for lv in LEVELS:
            b, a = at(before[lv][name], 50), at(after[lv][name], 50)
            cells.append(f"{b['pedidos_por_s']:.0f} → {a['pedidos_por_s']:.0f}" if b and a else "-")
        print(f"| {NAMES[name]} | " + " | ".join(cells) + " |")

    print("\n## Onde a API deixa de responder (pedidos em simultâneo)\n")
    print("| Nível | Antes | Depois |")
    print("|---|---|---|")
    for lv in LEVELS:
        row = []
        for data in (before[lv], after[lv]):
            firsts = set()
            top = 0
            for name, levels in data.items():
                if name in UNPAGINATED:
                    continue
                top = max(top, *(x["concorrencia"] for x in levels))
                firsts.add(next((x["concorrencia"] for x in levels if x["falhas"]), None))
            failing = sorted(f for f in firsts if f)
            row.append(f"colapso aos {failing[0]}" if failing else f"sem falhas até {top}")
        print(f"| {lv} | {row[0]} | {row[1]} |")

    print("\n## Corrida de reservas para a mesma sala e hora\n")
    print("Em cada ronda, todos os pedidos pedem o mesmo horário: o esperado é aceitar 1.\n")
    print("| Nível | Pedidos | Antes | Depois |")
    print("|---|---|---|---|")
    for lv in LEVELS:
        b_race, a_race = load(before_dir, "race", lv), load(after_dir, "race", lv)
        for b, a in zip(b_race, a_race, strict=True):

            def cell(r):
                errors = r["respostas"].get("500", 0)
                timeouts = r["respostas"].get("ReadTimeout", 0)
                return (
                    f"1 aceite em {r['rondas_com_exatamente_1_aceite']}/{r['rondas']}; "
                    f"duplicadas {r['rondas_com_reserva_duplicada']}; erros 500: {errors}; "
                    f"timeouts: {timeouts}"
                )

            print(f"| {lv} | {b['pedidos_simultaneos']} | {cell(b)} | {cell(a)} |")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
