"""Teste de carga contra a API a correr (por defeito em http://127.0.0.1:18000).

Uso (com a API a apontar para a base roomly_bench, ver README):
    uv run python -m bench.load ramp --label 10k --server-pid 1234
    uv run python -m bench.load race --label 10k

Não usa o assistente de IA: cada pedido gastaria tokens do Groq e mediria o limite do plano
gratuito, não o do sistema.
"""

import argparse
import asyncio
import json
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

BASE = os.getenv("BENCH_API", "http://127.0.0.1:18000")
RESULTS = Path(__file__).resolve().parent / "results"
PASSWORD = "bench-password-123"
LISBON = ZoneInfo("Europe/Lisbon")
TODAY = datetime.now(LISBON).date()
FIRST = TODAY.replace(day=1)
NEXT_MONTH = (FIRST + timedelta(days=32)).replace(day=1)

# Listas que devolvem a tabela inteira (sem paginação): medem-se só com pouca concorrência,
# para a resposta gigante não esgotar a memória do PC.
UNPAGINATED = {"todas_as_reservas", "utilizadores", "reportes"}

# nome -> (caminho, parâmetros, papel de quem pede)
SCENARIOS: dict[str, tuple[str, dict, str]] = {
    "salas": ("/api/rooms", {}, "user"),
    "disponibilidade": (
        "/api/rooms/available",
        {"date": TODAY.isoformat(), "start_time": "10:00:00", "end_time": "11:00:00"},
        "user",
    ),
    "calendario_mes": (
        "/api/reservations/calendar",
        {"start": FIRST.isoformat(), "end": NEXT_MONTH.isoformat()},
        "user",
    ),
    "dashboard": ("/api/reports/dashboard", {}, "admin"),
    "minhas_reservas": ("/api/reservations/my", {}, "user"),
    "reservas_da_sala": ("/api/reservations/by-room", {"room_id": 1}, "user"),
    "todas_as_reservas": ("/api/reservations/all", {}, "admin"),
    "utilizadores": ("/api/users", {}, "admin"),
    "reportes": ("/api/reports", {}, "admin"),
}


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p))]


def server_rss_mb(pid: int | None) -> float | None:
    if not pid:
        return None
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS"):
                return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


async def login(email: str) -> dict[str, str]:
    async with httpx.AsyncClient(base_url=BASE, timeout=30) as client:
        reply = await client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        reply.raise_for_status()
        return {"Authorization": f"Bearer {reply.json()['token']}"}


async def run_level(name: str, concurrency: int, seconds: float, tokens: dict) -> dict:
    path, params, role = SCENARIOS[name]
    headers = tokens[role]
    samples: list[tuple[float, object, int]] = []
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(base_url=BASE, timeout=30, limits=limits) as client:
        deadline = time.perf_counter() + seconds

        async def worker() -> None:
            while time.perf_counter() < deadline:
                started = time.perf_counter()
                try:
                    reply = await client.get(path, params=params, headers=headers)
                    samples.append(
                        (time.perf_counter() - started, reply.status_code, len(reply.content))
                    )
                except httpx.HTTPError as error:
                    samples.append((time.perf_counter() - started, type(error).__name__, 0))

        started = time.perf_counter()
        await asyncio.gather(*(worker() for _ in range(concurrency)))
        elapsed = time.perf_counter() - started
    latencies = [s[0] * 1000 for s in samples]
    failures: dict[str, int] = {}
    for _, status, _ in samples:
        if status != 200:
            failures[str(status)] = failures.get(str(status), 0) + 1
    return {
        "concorrencia": concurrency,
        "pedidos": len(samples),
        "pedidos_por_s": round(len(samples) / elapsed, 1),
        "p50_ms": round(percentile(latencies, 0.50), 1),
        "p95_ms": round(percentile(latencies, 0.95), 1),
        "p99_ms": round(percentile(latencies, 0.99), 1),
        "max_ms": round(max(latencies), 1),
        "resposta_kb": round(sum(s[2] for s in samples) / len(samples) / 1024, 1),
        "falhas": failures,
        "taxa_falhas": round(sum(failures.values()) / len(samples), 4),
    }


async def ramp(args: argparse.Namespace) -> None:
    tokens = {"user": await login("user1@bench.test"), "admin": await login("admin@bench.test")}
    names = args.scenarios or list(SCENARIOS)
    report: dict[str, list[dict]] = {}
    for name in names:
        levels = [1, 4] if name in UNPAGINATED else args.concurrency
        report[name] = []
        print(f"\n== {name}", flush=True)
        for concurrency in levels:
            level = await run_level(name, concurrency, args.seconds, tokens)
            level["rss_servidor_mb"] = server_rss_mb(args.server_pid)
            report[name].append(level)
            print(
                f"  c={concurrency:<4} {level['pedidos_por_s']:>8} req/s  "
                f"p50={level['p50_ms']:>8} ms  "
                f"p95={level['p95_ms']:>8} ms  falhas={level['falhas'] or '-'}  "
                f"RSS={level['rss_servidor_mb'] and round(level['rss_servidor_mb'])} MB",
                flush=True,
            )
            if level["taxa_falhas"] > 0.05 or level["p95_ms"] > args.stop_p95_ms:
                print("  -> limite atingido: a parar este cenário", flush=True)
                break
    save(args.label, "ramp", report)


async def race(args: argparse.Namespace) -> None:
    """K pedidos simultâneos para a MESMA sala e hora: tem de passar exactamente um."""
    headers = await login("user1@bench.test")
    summary = []
    async with httpx.AsyncClient(base_url=BASE, timeout=60) as client:
        for k in args.concurrency:
            wins = double = 0
            statuses: dict[str, int] = {}
            for round_number in range(args.rounds):
                day = date(2031, 1, 1) + timedelta(
                    days=round_number + k + args.offset
                )  # horário só deste teste
                body = {
                    "room_id": 1 + round_number % 50,
                    "start_time": f"{day} 10:00:00",
                    "end_time": f"{day} 11:00:00",
                    "purpose": f"corrida {k}",
                }
                replies = await asyncio.gather(
                    *(
                        client.post("/api/reservations", json=body, headers=headers)
                        for _ in range(k)
                    ),
                    return_exceptions=True,
                )
                codes = [
                    r.status_code if isinstance(r, httpx.Response) else type(r).__name__
                    for r in replies
                ]
                for code in codes:
                    statuses[str(code)] = statuses.get(str(code), 0) + 1
                created = codes.count(201)
                wins += created == 1
                double += created > 1
            summary.append(
                {
                    "pedidos_simultaneos": k,
                    "rondas": args.rounds,
                    "rondas_com_exatamente_1_aceite": wins,
                    "rondas_com_reserva_duplicada": double,
                    "respostas": statuses,
                }
            )
            print(
                f"  k={k:<4} 1 aceite em {wins}/{args.rounds} rondas; "
                f"duplicadas={double}; {statuses}",
                flush=True,
            )
    save(args.label, "race", summary)


def save(label: str, kind: str, data) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{kind}_{label}.json"
    if kind == "ramp" and path.exists():  # cada cenário corre à parte: juntam-se no mesmo ficheiro
        data = {**json.loads(path.read_text())["resultados"], **data}
    stamp = datetime.now(LISBON).strftime("%Y-%m-%d %H:%M")
    path.write_text(
        json.dumps({"data": stamp, "base": BASE, "resultados": data}, indent=2, ensure_ascii=False)
    )
    print(f"\nGuardado em {path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("ramp", "race"):
        sub = commands.add_parser(name)
        sub.add_argument("--label", required=True, help="nome do resultado, ex.: 10k")
        sub.add_argument(
            "--concurrency", type=int, nargs="+", default=[1, 5, 10, 25, 50, 75, 100, 200]
        )
        if name == "ramp":
            sub.add_argument("--seconds", type=float, default=6)
            sub.add_argument("--scenarios", nargs="+", choices=list(SCENARIOS))
            sub.add_argument("--server-pid", type=int)
            sub.add_argument("--stop-p95-ms", type=float, default=5000)
        else:
            sub.add_argument("--rounds", type=int, default=20)
            sub.add_argument("--offset", type=int, default=0, help="desloca os dias usados")
    args = parser.parse_args()
    asyncio.run(ramp(args) if args.command == "ramp" else race(args))


if __name__ == "__main__":
    main()
