import asyncio
import json

import pytest
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_stream_ticket,
    decode_access_token,
    decode_stream_ticket,
)
from app.models.room import Room
from app.models.user import User
from app.services.events import Broker, event_stream


def run(coroutine):
    return asyncio.run(coroutine)


async def next_event(stream, timeout=3.0) -> str:
    return await asyncio.wait_for(anext(stream), timeout)


def parse(event: str) -> tuple[str, dict]:
    name, data = event.strip().split("\n")
    return name.removeprefix("event: "), json.loads(data.removeprefix("data: "))


# --- bilhetes ---


def test_a_ticket_cannot_be_used_as_a_session_token_and_vice_versa():
    ticket, token = create_stream_ticket(7), create_access_token(7)

    assert decode_stream_ticket(ticket) == 7
    assert decode_access_token(ticket) is None
    assert decode_stream_ticket(token) is None


def test_ticket_endpoint_needs_a_session(client, headers_for):
    assert client.post("/api/events/ticket").status_code == 401

    ticket = client.post("/api/events/ticket", headers=headers_for()).json()["ticket"]

    assert decode_stream_ticket(ticket) is not None


@pytest.mark.parametrize("ticket", ["lixo", ""])
def test_stream_rejects_invalid_tickets(client, ticket):
    assert client.get("/api/events", params={"ticket": ticket}).status_code == 401


def test_stream_rejects_a_session_token_in_the_url(client, headers_for):
    token = headers_for()["Authorization"].removeprefix("Bearer ")

    assert client.get("/api/events", params={"ticket": token}).status_code == 401


def test_stream_rejects_inactive_users(client, session, headers_for):
    headers = headers_for()
    ticket = client.post("/api/events/ticket", headers=headers).json()["ticket"]
    session.query(User).update({User.is_active: False})
    session.commit()

    assert client.get("/api/events", params={"ticket": ticket}).status_code == 401


# --- fluxo de eventos (sem base de dados) ---


def test_stream_sends_connected_then_one_update_for_a_burst_of_changes():
    async def scenario():
        broker = Broker()
        stream = event_stream(broker, debounce=0.05)
        assert parse(await next_event(stream)) == ("connected", {"status": "ok"})

        broker.publish(["reservations"])
        broker.publish(["rooms"])
        broker.publish(["reservations"])
        name, data = parse(await next_event(stream))
        await stream.aclose()
        return name, data["changed"], len(broker.subscriptions)

    assert run(scenario()) == ("update", ["reservations", "rooms"], 0)


def test_each_connection_receives_the_changes():
    async def scenario():
        broker = Broker()
        first, second = event_stream(broker), event_stream(broker)
        await next_event(first)
        await next_event(second)
        broker.publish(["reports"])
        return [parse(await next_event(s))[1]["changed"] for s in (first, second)]

    assert run(scenario()) == [["reports"], ["reports"]]


def test_stream_sends_heartbeats_when_nothing_happens():
    async def scenario():
        stream = event_stream(Broker(), heartbeat=0.05)
        await next_event(stream)
        return await next_event(stream)

    assert run(scenario()) == ": heartbeat\n\n"


def test_stream_ends_by_itself_after_the_maximum_time():
    async def scenario():
        broker = Broker()
        stream = event_stream(broker, heartbeat=0.05, max_seconds=0.2)
        return [event async for event in stream], len(broker.subscriptions)

    events, remaining = run(scenario())

    assert events[0].startswith("event: connected")
    assert remaining == 0


def test_stopping_the_broker_ends_open_streams():
    async def scenario():
        broker = Broker()
        stream = event_stream(broker)
        await next_event(stream)
        pending = asyncio.create_task(anext(stream, None))
        await asyncio.sleep(0.05)
        await broker.stop()
        return await asyncio.wait_for(pending, 2)

    assert run(scenario()) is None


# --- avisos reais do PostgreSQL ---


def commit_change(engine) -> None:
    with Session(engine) as db:
        room = Room(name="Sala SSE", capacity=5)
        db.add(room)
        db.commit()
        db.delete(room)
        db.commit()


def test_a_database_change_reaches_the_stream(engine):
    async def scenario():
        broker = Broker()
        broker.start()
        stream = event_stream(broker, debounce=0.1)
        try:
            await next_event(stream)
            await asyncio.sleep(0.5)  # dá tempo ao LISTEN para ficar ativo
            await asyncio.get_running_loop().run_in_executor(None, commit_change, engine)
            return parse(await next_event(stream, timeout=5))
        finally:
            await stream.aclose()
            await broker.stop()

    name, data = run(scenario())

    assert name == "update"
    assert data["changed"] == ["rooms"]


def test_a_rolled_back_change_sends_nothing(engine):
    def rollback_change() -> None:
        with Session(engine) as db:
            db.add(Room(name="Nunca existiu", capacity=5))
            db.flush()
            db.rollback()

    async def scenario():
        broker = Broker()
        broker.start()
        stream = event_stream(broker, debounce=0.05, heartbeat=1.0)
        try:
            await next_event(stream)
            await asyncio.sleep(0.5)
            await asyncio.get_running_loop().run_in_executor(None, rollback_change)
            return await next_event(stream, timeout=5)
        finally:
            await stream.aclose()
            await broker.stop()

    assert run(scenario()) == ": heartbeat\n\n"
