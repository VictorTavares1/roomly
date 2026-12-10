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
    # Desde a fase 2, pede um dia (janela obrigatória); antes devolvia as próximas 50.
    "reservas_da_sala": (
        "/api/reservations/by-room",
        {"room_id": 1, "start": TODAY.isoformat(), "end": (TODAY + timedelta(days=1)).isoformat()},
        "user",
    ),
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
    # Mede a regra da base de dados contra sobreposições, não os limites por utilizador (duração,
    # antecedência, 10 reservas ativas): por isso usa o admin, que está isento desses limites.
    headers = await login("admin@bench.test")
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


async def assistant_level(tokens: list[dict], probe_headers: dict, seconds: float):
    """Um nível: as conversas em ciclo e, ao mesmo tempo, a sonda a GET /api/rooms."""
    chats: list[tuple[float, object]] = []
    probes: list[tuple[float, object]] = []
    limits = httpx.Limits(
        max_connections=len(tokens) + 5, max_keepalive_connections=len(tokens) + 5
    )
    async with httpx.AsyncClient(base_url=BASE, timeout=60, limits=limits) as client:
        deadline = time.perf_counter() + seconds

        async def timed(samples: list, request) -> object:
            started = time.perf_counter()
            try:
                status: object = (await request).status_code
            except httpx.HTTPError as error:
                status = type(error).__name__
            samples.append((time.perf_counter() - started, status))
            return status

        async def chat_worker(headers: dict) -> None:
            while time.perf_counter() < deadline:
                body = {"message": "Que reservas tenho?"}
                request = client.post("/api/assistant/chat", json=body, headers=headers)
                if await timed(chats, request) != 200:
                    await asyncio.sleep(0.5)  # um cliente real não repete logo

        async def probe() -> None:
            while time.perf_counter() < deadline:
                await timed(probes, client.get("/api/rooms", headers=probe_headers))
                await asyncio.sleep(0.2)

        await asyncio.gather(probe(), *(chat_worker(h) for h in tokens))
    return chats, probes


def count_statuses(samples) -> dict[str, int]:
    result: dict[str, int] = {}
    for _, status in samples:
        result[str(status)] = result.get(str(status), 0) + 1
    return result


async def assistant(args: argparse.Namespace) -> None:
    """K conversas simultâneas com um LLM lento, e uma sonda que mede GET /api/rooms ao mesmo tempo.

    A pergunta é: enquanto as conversas esperam pelo modelo, o resto da API continua a responder?
    Cada nível usa contas diferentes, para o limite de 20 mensagens por utilizador não interferir.
    """
    probe_headers = await login("admin@bench.test")
    first_user = 1
    summary = []
    for k in args.concurrency:
        tokens = await asyncio.gather(
            *(login(f"user{n}@bench.test") for n in range(first_user, first_user + k))
        )
        first_user += k
        chats, probes = await assistant_level(list(tokens), probe_headers, args.seconds)
        probe_ms = [s[0] * 1000 for s in probes]
        ok_chats = [s[0] * 1000 for s in chats if s[1] == 200]
        level = {
            "conversas_simultaneas": k,
            "respostas_do_assistente": count_statuses(chats),
            "conversa_p50_ms": round(percentile(ok_chats, 0.5), 1) if ok_chats else None,
            "sonda_pedidos": len(probes),
            "sonda_respostas": count_statuses(probes),
            "sonda_p50_ms": round(percentile(probe_ms, 0.5), 1),
            "sonda_p95_ms": round(percentile(probe_ms, 0.95), 1),
            "sonda_max_ms": round(max(probe_ms), 1),
        }
        summary.append(level)
        print(
            f"  k={k:<3} assistente={level['respostas_do_assistente']}  "
            f"GET /api/rooms: p50={level['sonda_p50_ms']} ms p95={level['sonda_p95_ms']} ms "
            f"max={level['sonda_max_ms']} ms {level['sonda_respostas']}",
            flush=True,
        )
    save(args.label, "assistant", summary)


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
    sub = commands.add_parser("assistant")
    sub.add_argument("--label", required=True)
    sub.add_argument("--concurrency", type=int, nargs="+", default=[5, 15, 30])
    sub.add_argument("--seconds", type=float, default=20)
    args = parser.parse_args()
    runner = {"ramp": ramp, "race": race, "assistant": assistant}[args.command]
    asyncio.run(runner(args))


if __name__ == "__main__":
    main()
