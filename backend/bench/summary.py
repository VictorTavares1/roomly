"""Resume os resultados de uma pasta (ex.: bench/results/antes) em tabelas Markdown.

Uso: uv run python -m bench.summary bench/results/antes > bench/results/antes/RESUMO.md
"""

import json
import sys
from pathlib import Path

LEVELS = ("10k", "100k", "500k")


def main(folder: Path) -> None:
    print(f"# Resultados ({folder.name})\n")
    print(
        "Tempo da resposta (mediana, p50) com 1 pedido de cada vez, "
        "e pedidos por segundo no pico.\n"
    )
    ramps = {}
    for label in LEVELS:
        path = folder / f"ramp_{label}.json"
        if path.exists():
            ramps[label] = json.loads(path.read_text())["resultados"]
    names = list(next(iter(ramps.values())))
    print("| Cenário | " + " | ".join(f"{lv}: 1 pedido" for lv in ramps) + " | pico req/s (10k) |")
    print("|---|" + "---|" * (len(ramps) + 1))
    for name in names:
        cells = []
        for data in ramps.values():
            one = next((x for x in data.get(name, []) if x["concorrencia"] == 1), None)
            cells.append(f"{one['p50_ms']:.0f} ms" if one else "-")
        first = ramps[next(iter(ramps))].get(name, [])
        ok = [x for x in first if not x["falhas"]]
        peak = max((x["pedidos_por_s"] for x in ok), default=None)
        print(f"| {name} | " + " | ".join(cells) + f" | {peak if peak else '-'} |")

    print("\nConcorrência: primeiro degrau com falhas (cenários paginados).\n")
    for label, data in ramps.items():
        firsts = {
            next((x["concorrencia"] for x in lv if x["falhas"]), None)
            for name, lv in data.items()
            if name not in ("utilizadores", "reportes", "todas_as_reservas", "calendario_mes")
        }
        print(f"- {label}: {sorted(f for f in firsts if f) or 'sem falhas'} pedidos em simultâneo")

    print(
        "\nCorrida de reservas (mesma sala e hora). "
        "Rondas com exatamente 1 aceite / duplicadas / erros 500:\n"
    )
    print("| Nível | 10 | 50 | 100 | 200 |")
    print("|---|---|---|---|---|")
    for label in ramps:
        race = json.loads((folder / f"race_{label}.json").read_text())["resultados"]
        cells = [
            f"{r['rondas_com_exatamente_1_aceite']}/{r['rondas']} · "
            f"{r['rondas_com_reserva_duplicada']} · "
            f"{r['respostas'].get('500', 0)}"
            for r in race
        ]
        print(f"| {label} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
