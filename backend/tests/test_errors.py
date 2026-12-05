"""Erros inesperados: formato que o frontend lê, sem detalhes internos, com um código no log."""

import logging

from app.api.deps import get_current_user
from app.main import app

ORIGIN = "http://localhost:5173"  # origem do frontend em desenvolvimento (CORS_ORIGINS)


def broken_dependency():
    raise RuntimeError("detalhe interno: ligação a db-interna:5432")


def test_an_unexpected_error_hides_the_details_and_logs_them_with_a_code(client, caplog):
    app.dependency_overrides[get_current_user] = broken_dependency

    with caplog.at_level(logging.ERROR):
        response = client.get("/api/rooms", headers={"Origin": ORIGIN})

    assert response.status_code == 500
    body = response.json()
    assert body["status"] == "erro"
    assert "detalhe interno" not in response.text
    assert "Traceback" not in response.text
    request_id = response.headers["X-Request-ID"]
    assert request_id in body["mensagem"]  # o utilizador pode indicar o código à administração
    # Sem os cabeçalhos CORS, o browser nem deixava o frontend ler esta resposta.
    assert response.headers["access-control-allow-origin"] == ORIGIN
    # O detalhe fica só no log do servidor, com o mesmo código.
    assert request_id in caplog.text
    assert "detalhe interno" in caplog.text


def test_expected_errors_keep_their_status_and_message(client):
    response = client.get("/api/rooms")  # sem sessão iniciada

    assert response.status_code == 401
    assert response.json()["status"] == "erro"
    assert "X-Request-ID" not in response.headers
