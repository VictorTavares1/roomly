"""Regra das palavras-passe novas (D5): comprimento, sem regras de composição, sem as comuns."""

import pytest

from app.services.passwords import MAX_LENGTH, MIN_LENGTH, WeakPassword, check_new_password

# Uma frase comprida e sem repetições, cortada ao tamanho que se quiser.
LONG_TEXT = "".join(f"frase {i}, " for i in range(40))


@pytest.mark.parametrize(
    "password",
    [
        "o gato do vizinho come bolachas",  # só letras e espaços: não há regras de composição
        "planeta verde 7",  # exatamente 15 caracteres
        "ação é o coração da canção",  # acentos contam como um carácter cada
        LONG_TEXT[:128],  # o máximo
    ],
)
def test_long_passphrases_are_accepted(password):
    assert MIN_LENGTH <= len(password) <= MAX_LENGTH
    check_new_password(password)  # não levanta erro


def test_the_limits_follow_d5():
    assert MIN_LENGTH == 15
    assert MAX_LENGTH >= 64


@pytest.mark.parametrize("password", ["planeta verde!", "curta", ""])
def test_short_passwords_are_refused_with_the_minimum_in_the_message(password):
    with pytest.raises(WeakPassword, match="15 caracteres"):
        check_new_password(password)


def test_very_long_passwords_are_refused():
    with pytest.raises(WeakPassword, match="128"):
        check_new_password(LONG_TEXT[:129])


@pytest.mark.parametrize(
    "password",
    [
        "aaaaaaaaaaaaaaaa",  # um só carácter
        "aaaabbbbaaaabbbb",  # quase nenhuma variedade
        "passwordpassword",  # uma palavra repetida
        "PasswordPassword",  # maiúsculas não ajudam
        "abcabcabcabcabcabc",
        "123456789012345",  # sequência
        "1 2 3 4 5 6 7 8 9 0 1 2 3 4 5",  # a mesma, com espaços
        "zyxwvutsrqponmlk",  # sequência ao contrário
        "qwertyuiopasdfghjkl",  # fila do teclado
        "!@#$%^&*()_+{}|:",  # só símbolos
        "correct horse battery staple",  # lista: exemplo famoso
        "1qaz2wsx3edc4rfv",  # lista: padrão do teclado
        "palavrapasse123",  # lista: comum em português
        "Roomly123456789",  # lista: o nome do próprio serviço
    ],
)
def test_common_and_predictable_passwords_are_refused(password):
    with pytest.raises(WeakPassword, match="comum"):
        check_new_password(password)
