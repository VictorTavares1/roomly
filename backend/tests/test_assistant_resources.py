"""O assistente não pode prender recursos (ligações à BD, threads) enquanto espera pelo modelo.

Estes testes usam o pool de ligações verdadeiro. Os outros testes partilham uma única ligação por
teste, e aí uma medição do pool não mostraria nada.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai.llm import GroqChatModel, LLMReply, ToolCall
from app.api import assistant as assistant_api
from app.core import config
from app.core.db import MAX_OVERFLOW, POOL_SIZE
from app.core.security import create_access_token
from app.models.activity_log import ActivityLog
from app.models.user import User

URL = "/api/assistant/chat"


@pytest.fixture
def real_client(engine):
    """Cliente da API sem a sessão partilhada; o que grava apaga-se no fim."""
    from fastapi.testclient import TestClient

    from app.main import app

    assistant_api.limiter.reset()
    with Session(engine) as db:
        user = User(name="Beatriz", email="beatriz.pool@example.com", password_hash="x")
        db.add(user)
        db.commit()
        user_id = user.id
    yield TestClient(app), {"Authorization": f"Bearer {create_access_token(user_id)}"}
    app.dependency_overrides.clear()
    with Session(engine) as db:
        db.execute(delete(ActivityLog).where(ActivityLog.user_id == user_id))
        db.execute(delete(User).where(User.id == user_id))
        db.commit()


def use_model(model) -> None:
    from app.main import app

    app.dependency_overrides[assistant_api.get_chat_model] = lambda: model


class RecordingModel:
    """Pede uma ferramenta e depois responde; regista as ligações ocupadas em cada chamada."""

    def __init__(self, engine):
        self.engine = engine
        self.connections_in_use: list[int] = []

    def chat(self, messages, tools):
        self.connections_in_use.append(self.engine.pool.checkedout())
        if messages[-1]["role"] == "tool":
            return LLMReply("Não tens reservas.")
        return LLMReply(None, [ToolCall("c1", "list_my_reservations", "{}")])


class HangingModel:
    """Fica à espera (como um LLM lento) até o teste o libertar."""

    def __init__(self):
        self.release = threading.Event()

    def chat(self, messages, tools):
        self.release.wait(timeout=15)
        return LLMReply("Olá.")


def answers_within(seconds: float, request) -> tuple[bool, object]:
    """Faz o pedido noutra thread e diz se respondeu a tempo (sem bloquear o teste)."""
    result = {}
    thread = threading.Thread(target=lambda: result.setdefault("response", request()))
    thread.start()
    thread.join(timeout=seconds)
    return not thread.is_alive(), (thread, result)


def test_no_database_connection_is_held_while_waiting_for_the_model(real_client, engine):
    client, headers = real_client
    model = RecordingModel(engine)
    use_model(model)

    response = client.post(URL, json={"message": "Que reservas tenho?"}, headers=headers)

    assert response.status_code == 200
    # Antes da primeira chamada e depois da ferramenta: nenhuma ligação ocupada.
    assert model.connections_in_use == [0, 0]


def test_the_api_keeps_answering_while_conversations_wait_for_the_model(real_client):
    client, headers = real_client
    model = HangingModel()
    use_model(model)
    hanging = POOL_SIZE + MAX_OVERFLOW  # se cada conversa segurasse uma ligação, esgotava o pool

    with ThreadPoolExecutor(hanging) as pool:
        chats = [
            pool.submit(client.post, URL, json={"message": "olá"}, headers=headers)
            for _ in range(hanging)
        ]
        time.sleep(0.5)  # as conversas já estão à espera do modelo
        in_time, (probe, result) = answers_within(
            3, lambda: client.get("/api/rooms", headers=headers)
        )
        model.release.set()
        probe.join()
        for chat in chats:
            chat.result()

    assert in_time, "GET /api/rooms ficou à espera das conversas"
    assert result["response"].status_code == 200


def test_conversations_over_the_limit_get_a_503_right_away(real_client, monkeypatch):
    client, headers = real_client
    model = HangingModel()
    use_model(model)
    monkeypatch.setattr(assistant_api, "slots", threading.BoundedSemaphore(2), raising=False)

    with ThreadPoolExecutor(2) as pool:
        busy = [pool.submit(client.post, URL, json={"message": "olá"}, headers=headers)]
        busy.append(pool.submit(client.post, URL, json={"message": "olá"}, headers=headers))
        time.sleep(0.5)
        in_time, (extra, result) = answers_within(
            2, lambda: client.post(URL, json={"message": "olá"}, headers=headers)
        )
        model.release.set()
        extra.join()
        statuses = sorted(future.result().status_code for future in busy)

    assert in_time, "a conversa a mais ficou à espera em vez de ser recusada"
    response = result["response"]
    assert response.status_code == 503
    assert response.json()["type"] == "message" and response.json()["status"] == "erro"
    assert statuses == [200, 200]


def test_a_conversation_has_a_total_time_limit(real_client, monkeypatch):
    client, headers = real_client

    class SlowToolModel:
        def chat(self, messages, tools):
            time.sleep(0.3)
            return LLMReply(None, [ToolCall("c1", "list_my_reservations", "{}")])

    use_model(SlowToolModel())
    monkeypatch.setattr(config, "ASSISTANT_DEADLINE_SECONDS", 0.5, raising=False)

    response = client.post(URL, json={"message": "olá"}, headers=headers)

    assert response.status_code == 503
    assert response.json()["status"] == "erro"


def test_the_model_client_has_an_explicit_timeout_and_no_hidden_retries():
    model = GroqChatModel("gsk_teste", "openai/gpt-oss-120b")

    expected = (getattr(config, "LLM_TIMEOUT_SECONDS", None), 0)
    assert (model.client.timeout, model.client.max_retries) == expected


def test_a_conversation_refused_for_lack_of_room_does_not_use_up_the_quota(
    real_client, monkeypatch
):
    # O limite por utilizador protege a quota do Groq; uma conversa recusada (503) não a gasta.
    client, headers = real_client
    model = HangingModel()
    use_model(model)
    monkeypatch.setattr(assistant_api, "slots", threading.BoundedSemaphore(1), raising=False)

    with ThreadPoolExecutor(1) as pool:
        busy = pool.submit(client.post, URL, json={"message": "olá"}, headers=headers)
        time.sleep(0.5)
        refused = [
            client.post(URL, json={"message": "olá"}, headers=headers).status_code
            for _ in range(assistant_api.limiter.max_events)
        ]
        model.release.set()
        assert busy.result().status_code == 200

    assert set(refused) == {503}
    assert client.post(URL, json={"message": "olá"}, headers=headers).status_code == 200
