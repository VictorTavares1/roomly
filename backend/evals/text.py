import re
import unicodedata


def norm(text: str) -> str:
    """Minúsculas, sem acentos e com espaços normais: para comparar textos com tolerância."""
    text = unicodedata.normalize("NFKD", text.replace(" ", " ").replace(" ", " "))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", text).strip()


def first_word(text: str) -> str:
    words = norm(text).split()
    return words[0].strip(",.:;!?") if words else ""
