"""Limite de pedidos em simultâneo.

Sem este limite, com muitos pedidos ao mesmo tempo a API bloqueava por completo (medido: 75
pedidos em simultâneo davam timeout em todos). A causa era um bloqueio mútuo entre dois recursos:

- cada pedido agarra uma ligação à base de dados logo na verificação do token e só a larga no fim;
- mas, para continuar, o pedido precisa de outra thread, e as 40 threads do servidor estavam todas
  paradas à espera de uma ligação (o pool só tem 15).

Quando há mais pedidos dentro da aplicação do que ligações + threads, ninguém avança. Com o limite
abaixo dessa soma, isso não pode acontecer: os pedidos a mais esperam aqui, à entrada, onde esperar
não custa uma thread nem uma ligação.
"""

import asyncio

from app.core.db import MAX_OVERFLOW, POOL_SIZE

# Número de threads que o servidor usa para correr código síncrono (o valor por defeito do
# AnyIO, agora explícito para o limite abaixo depender dele).
THREADPOOL_SIZE = 40

# Tem de ficar abaixo de (ligações + threads); a margem é de 5.
MAX_IN_FLIGHT = POOL_SIZE + MAX_OVERFLOW + THREADPOOL_SIZE - 5


class LimitInFlight:
    """Middleware ASGI: no máximo `limit` pedidos HTTP em curso; os outros esperam.

    Escrito em ASGI puro, e não com @app.middleware("http"), para segurar o lugar até a aplicação
    inteira acabar (incluindo o fecho da sessão da base de dados), e não só até aos cabeçalhos.
    """

    def __init__(self, app, limit: int = MAX_IN_FLIGHT, exclude_paths: tuple[str, ...] = ()):
        self.app = app
        self.semaphore = asyncio.Semaphore(limit)
        # Caminhos exatos, e não prefixos: "/api/events/ticket" é um pedido normal e conta.
        self.exclude_paths = frozenset(exclude_paths)

    async def __call__(self, scope, receive, send):
        # As ligações SSE ficam abertas muito tempo: não podem ocupar lugares neste limite.
        if scope["type"] != "http" or scope["path"] in self.exclude_paths:
            await self.app(scope, receive, send)
            return
        async with self.semaphore:
            await self.app(scope, receive, send)
