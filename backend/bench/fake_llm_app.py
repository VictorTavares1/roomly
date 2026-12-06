"""A API real, com um LLM falso e lento: mede o assistente sem gastar tokens do Groq.

Só substitui o modelo (pela mesma dependência que os testes usam); o resto da aplicação é o real.
Uso: uv run uvicorn bench.fake_llm_app:app --port 18000   (BENCH_LLM_DELAY: segundos por conversa)
"""

import os
import time

from app.ai.llm import LLMReply, ToolCall
from app.api.assistant import get_chat_model
from app.main import app

DELAY = float(os.getenv("BENCH_LLM_DELAY", "2"))


class SlowFakeModel:
    """Como uma conversa típica: pede uma ferramenta, recebe o resultado e responde.

    Cada chamada espera metade do atraso com a thread parada, tal como o cliente do Groq.
    """

    def chat(self, messages, tools):
        time.sleep(DELAY / 2)
        if messages[-1]["role"] == "tool":
            return LLMReply(content="Resposta simulada.")
        return LLMReply(content=None, tool_calls=[ToolCall("1", "list_my_reservations", "{}")])


app.dependency_overrides[get_chat_model] = SlowFakeModel
