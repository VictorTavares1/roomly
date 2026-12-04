"""Modelo de linguagem para os evals: respeita os limites do plano gratuito do Groq.

O limite que importa é o de tokens por minuto. Em vez de esperar às cegas, este modelo conta
os tokens gastos na última janela de 60 segundos e só faz o pedido seguinte quando cabe; se
mesmo assim o Groq recusar, espera exatamente o tempo que ele indica (`retry-after`).
"""

import sys
import time
from collections import deque

from app.ai.llm import ChatModel, LLMBusy, LLMReply

WINDOW_SECONDS = 60.0
TOKEN_BUDGET = 7000  # o limite do plano gratuito é 8000 por minuto; fica uma margem
FIRST_ESTIMATE = 2500  # tokens esperados do primeiro pedido, antes de haver medições


class PacedModel:
    def __init__(self, inner: ChatModel, min_interval: float = 1.0, max_retries: int = 6) -> None:
        self.inner = inner
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.window: deque[tuple[float, int]] = deque()
        self.last_call = 0.0
        self.last_tokens = FIRST_ESTIMATE
        self.calls = 0
        self.rate_limit_retries = 0
        self.waited_seconds = 0.0

    def _sleep(self, seconds: float) -> None:
        if seconds > 0:
            self.waited_seconds += seconds
            time.sleep(seconds)

    def _wait_for_budget(self) -> None:
        while True:
            now = time.monotonic()
            while self.window and now - self.window[0][0] >= WINDOW_SECONDS:
                self.window.popleft()
            used = sum(tokens for _, tokens in self.window)
            if not self.window or used + self.last_tokens <= TOKEN_BUDGET:
                return
            self._sleep(self.window[0][0] + WINDOW_SECONDS - now + 0.5)

    def chat(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        for attempt in range(self.max_retries + 1):
            self._sleep(self.min_interval - (time.monotonic() - self.last_call))
            self._wait_for_budget()
            try:
                reply = self.inner.chat(messages, tools)
            except LLMBusy as busy:
                self.last_call = time.monotonic()
                self.rate_limit_retries += 1
                self._sleep((busy.retry_after or 20 * 2**attempt) + 1)
                continue
            self.last_call = time.monotonic()
            self.calls += 1
            if reply.tokens:
                self.window.append((self.last_call, reply.tokens))
                self.last_tokens = reply.tokens
            return reply
        raise LLMBusy


def progress(done: int, total: int, label: str) -> None:
    """Uma linha por caso, escrita logo (os testes demoram; assim vê-se que avançam)."""
    print(f"  [{done}/{total}] {label}", file=sys.stderr, flush=True)


def build_model(min_interval: float) -> PacedModel:
    from app.ai.llm import GroqChatModel
    from app.core import config

    if not config.GROQ_API_KEY:
        raise SystemExit("GROQ_API_KEY não definida (põe-na no .env da raiz do projeto).")
    return PacedModel(GroqChatModel(config.GROQ_API_KEY, config.GROQ_MODEL), min_interval)
