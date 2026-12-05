"""Regra das palavras-passe novas (decisão D5), num só sítio: API e linha de comandos.

Segue as recomendações atuais do NIST (SP 800-63B): comprimento mínimo de 15, máximo de
pelo menos 64, nenhuma regra de composição (obrigar a números e símbolos não torna as
palavras-passe mais fortes, só mais difíceis de lembrar) e recusa das comuns ou previsíveis.
Só se aplica a palavras-passe novas: as contas que já existem continuam a entrar com a sua.
"""

import re
from pathlib import Path

MIN_LENGTH = 15
MAX_LENGTH = 128  # o NIST pede pelo menos 64; o limite só evita textos enormes no Argon2

COMMON_FILE = Path(__file__).with_name("common_passwords.txt")

# Palavras óbvias numa palavra-passe. Se, sem elas, sobrar só números, uma sequência ou uma
# repetição (ex.: "roomly123456789", "password password"), a palavra-passe é previsível.
# Retiram-se das mais compridas para as mais curtas ("administrador" antes de "admin").
OBVIOUS_WORDS = sorted(
    {
        "palavrapasse", "administrador", "password", "passw0rd", "bemvindo", "portugal",
        "sporting", "iloveyou", "welcome", "letmein", "benfica", "palavra", "roomly", "qwerty",
        "azerty", "admin", "passe", "senha", "porto", "teamo",
    },
    key=len,
    reverse=True,
)  # fmt: skip
# Sequências: algarismos, alfabeto e a ordem do teclado, nos dois sentidos.
SEQUENCES = ("0123456789", "abcdefghijklmnopqrstuvwxyz", "1234567890qwertyuiopasdfghjklzxcvbnm")


class WeakPassword(ValueError):
    """A palavra-passe nova não cumpre a regra. A mensagem pode ser mostrada ao utilizador."""


def _core(password: str) -> str:
    """Minúsculas, sem espaços nem pontuação: "Pass Word!" e "password" contam como iguais."""
    return re.sub(r"[\W_]+", "", password.casefold())


def _load_common() -> frozenset[str]:
    lines = COMMON_FILE.read_text(encoding="utf-8").splitlines()
    return frozenset(_core(line) for line in lines if line.strip() and not line.startswith("#"))


COMMON = _load_common()


def _is_sequence(text: str) -> bool:
    for sequence in SEQUENCES:
        for direction in (sequence, sequence[::-1]):
            if text in direction * (len(text) // len(direction) + 2):
                return True
    return False


def _is_repetition(text: str) -> bool:
    """Um bocado repetido do princípio ao fim: "abcabcabc", "passwordpassword"."""
    return any(
        text == (text[:size] * (len(text) // size + 1))[: len(text)]
        for size in range(1, len(text) // 2 + 1)
    )


def _is_pattern(text: str) -> bool:
    return _is_sequence(text) or _is_repetition(text)


def is_predictable(password: str) -> bool:
    core = _core(password)
    # Quase sem variedade ("aaaabbbbaaaabbbb"), uma sequência ou uma repetição.
    if core in COMMON or len(set(core)) < 4 or _is_pattern(core):
        return True
    # Uma palavra óbvia mais números ou um padrão. Só números, sozinhos, não se recusam:
    # isso seria uma regra de composição.
    rest = core
    for word in OBVIOUS_WORDS:
        rest = rest.replace(word, "")
    return rest != core and (not rest or rest.isdigit() or _is_pattern(rest))


def check_new_password(password: str) -> None:
    """Levanta WeakPassword, com uma mensagem para o utilizador, se a palavra-passe não servir."""
    if len(password) < MIN_LENGTH:
        raise WeakPassword(
            f"A palavra-passe tem de ter pelo menos {MIN_LENGTH} caracteres. "
            "Uma frase fácil de lembrar funciona bem."
        )
    if len(password) > MAX_LENGTH:
        raise WeakPassword(f"A palavra-passe pode ter no máximo {MAX_LENGTH} caracteres.")
    if is_predictable(password):
        raise WeakPassword(
            "Essa palavra-passe é demasiado comum ou previsível. Experimenta uma frase só tua."
        )
