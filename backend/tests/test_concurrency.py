import asyncio

import httpx

from app.core.concurrency import MAX_IN_FLIGHT, THREADPOOL_SIZE, LimitInFlight
from app.core.db import MAX_OVERFLOW, POOL_SIZE, engine


class SlowApp:
    """ASGI mínima: demora 50 ms e regista quantos pedidos estão dentro ao mesmo tempo."""

    def __init__(self):
        self.inside = 0
        self.most_inside = 0

    async def __call__(self, scope, receive, send):
        self.inside += 1
        self.most_inside = max(self.most_inside, self.inside)
        await asyncio.sleep(0.05)
        self.inside -= 1
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def fire(app, path: str, count: int) -> list[int]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        replies = await asyncio.gather(*(client.get(path) for _ in range(count)))
    return [reply.status_code for reply in replies]


def test_no_more_than_the_limit_run_at_the_same_time_and_all_are_answered():
    inner = SlowApp()
    statuses = asyncio.run(fire(LimitInFlight(inner, limit=3), "/api/rooms", 20))
    assert inner.most_inside == 3
    assert statuses == [200] * 20  # os que esperam não são recusados, só adiados


def test_streams_do_not_use_up_places():
    inner = SlowApp()
    app = LimitInFlight(inner, limit=1, exclude_paths=("/api/events",))
    asyncio.run(fire(app, "/api/events", 5))
    assert inner.most_inside == 5  # ligações SSE ficam abertas muito tempo: o limite não as conta


def test_limit_stays_below_connections_plus_threads():
    # Com mais pedidos dentro da aplicação do que ligações + threads, as threads ficam à espera de
    # ligações e as ligações à espera de threads (bloqueio mútuo, medido no teste de carga).
    assert MAX_IN_FLIGHT < POOL_SIZE + MAX_OVERFLOW + THREADPOOL_SIZE


def test_engine_uses_the_pool_sizes_the_limit_is_based_on():
    assert engine.pool.size() == POOL_SIZE
    assert engine.pool._max_overflow == MAX_OVERFLOW


def test_only_the_stream_itself_is_left_out_of_the_limit():
    # Com a configuração real da aplicação: o bilhete do SSE é um pedido normal (usa a base de
    # dados) e conta para o limite; só a ligação SSE, que fica aberta muito tempo, fica de fora.
    from app.main import app

    [config] = [m for m in app.user_middleware if m.cls is LimitInFlight]
    ticket_app, stream_app = SlowApp(), SlowApp()

    asyncio.run(
        fire(LimitInFlight(ticket_app, 1, *config.args, **config.kwargs), "/api/events/ticket", 5)
    )
    asyncio.run(fire(LimitInFlight(stream_app, 1, *config.args, **config.kwargs), "/api/events", 5))

    assert ticket_app.most_inside == 1
    assert stream_app.most_inside == 5
