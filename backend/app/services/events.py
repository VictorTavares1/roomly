"""Atualizações em tempo real (Server-Sent Events).

Triggers na base de dados fazem NOTIFY quando uma tabela muda. Uma única ligação da API
fica a ouvir (LISTEN) e distribui o aviso por todos os browsers ligados. Os avisos só
dizem *o que* mudou ("reservations"), nunca os dados.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator

import psycopg
from sqlalchemy.engine import make_url

from app.core.db import DATABASE_URL

logger = logging.getLogger(__name__)

CHANNEL = "roomly_changes"
ENTITIES = frozenset({"reservations", "rooms", "reports"})
HEARTBEAT_SECONDS = 15.0
DEBOUNCE_SECONDS = 0.2  # junta várias mudanças seguidas num só aviso
MAX_STREAM_SECONDS = 600.0  # obriga o browser a reabrir (e a autenticar-se de novo)


class Subscription:
    def __init__(self) -> None:
        self.changed: set[str] = set()
        self.wakeup = asyncio.Event()
        self.closed = False

    def notify(self, entities) -> None:
        self.changed.update(entities)
        self.wakeup.set()

    def close(self) -> None:
        self.closed = True
        self.wakeup.set()

    def take(self) -> list[str]:
        changed, self.changed = sorted(self.changed), set()
        self.wakeup.clear()
        return changed


class Broker:
    def __init__(self, database_url: str = DATABASE_URL) -> None:
        url = make_url(database_url).set(drivername="postgresql")
        self.conninfo = url.render_as_string(hide_password=False)
        self.subscriptions: set[Subscription] = set()
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._listen())

    def close_streams(self) -> None:
        """Termina as ligações abertas, para a API poder desligar sem esperar por elas."""
        for subscription in list(self.subscriptions):
            subscription.close()

    async def stop(self) -> None:
        self.close_streams()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    def subscribe(self) -> Subscription:
        subscription = Subscription()
        self.subscriptions.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        self.subscriptions.discard(subscription)

    def publish(self, entities) -> None:
        for subscription in self.subscriptions:
            subscription.notify(entities)

    async def _listen(self) -> None:
        first_connection = True
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    self.conninfo, autocommit=True
                ) as connection:
                    await connection.execute(f"LISTEN {CHANNEL}")
                    if not first_connection:
                        # Avisos perdidos enquanto a ligação esteve em baixo: recarregar tudo.
                        self.publish(ENTITIES)
                    first_connection = False
                    async for notification in connection.notifies():
                        if notification.payload in ENTITIES:
                            self.publish([notification.payload])
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Ligação LISTEN perdida; nova tentativa em 2 s.")
                await asyncio.sleep(2)


def format_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def event_stream(
    broker: Broker,
    heartbeat: float = HEARTBEAT_SECONDS,
    debounce: float = DEBOUNCE_SECONDS,
    max_seconds: float = MAX_STREAM_SECONDS,
) -> AsyncIterator[str]:
    subscription = broker.subscribe()
    deadline = time.monotonic() + max_seconds
    try:
        yield format_event("connected", {"status": "ok"})
        while not subscription.closed and time.monotonic() < deadline:
            try:
                await asyncio.wait_for(subscription.wakeup.wait(), timeout=heartbeat)
            except TimeoutError:
                yield ": heartbeat\n\n"  # mantém a ligação viva através de proxies
                continue
            if subscription.closed:
                break
            await asyncio.sleep(debounce)
            yield format_event("update", {"changed": subscription.take(), "ts": int(time.time())})
    finally:
        broker.unsubscribe(subscription)
