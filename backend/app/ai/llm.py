"""Ligação ao modelo de linguagem.

O resto da aplicação só conhece a interface ChatModel, por isso nos testes usa-se um
modelo falso e a chave do Groq nunca é precisa para os correr.
"""

import logging
from dataclasses import dataclass, field
from typing import Protocol

import groq

from app.core import config

logger = logging.getLogger(__name__)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON em texto, exatamente como o modelo o escreveu


@dataclass
class LLMReply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    tokens: int = 0  # tokens gastos neste pedido (os evals usam-no para respeitar o limite)


class LLMUnavailable(Exception):
    """O modelo não respondeu (rede, limite de pedidos, chave inválida...)."""


class LLMBusy(LLMUnavailable):
    """O Groq está a limitar os pedidos (plano gratuito): vale a pena tentar daqui a pouco."""

    def __init__(self, retry_after: float | None = None) -> None:
        super().__init__()
        self.retry_after = retry_after  # segundos que o Groq pediu para esperar


class MalformedToolCall(Exception):
    """O modelo escreveu uma chamada a ferramenta que o Groq não conseguiu interpretar."""


class ChatModel(Protocol):
    def chat(self, messages: list[dict], tools: list[dict]) -> LLMReply: ...


class GroqChatModel:
    def __init__(self, api_key: str, model: str, timeout: float | None = None) -> None:
        self.model = model
        # Os modelos de raciocínio (gpt-oss) podem deixar o "pensamento" escapar para a resposta.
        # Reduzir o esforço de raciocínio piorou as ferramentas (5/8 contra 8/8): não se mexe.
        self.extra = {"include_reasoning": False} if model.startswith("openai/gpt-oss") else {}
        # Sem repetições automáticas: assim cada chamada dura no máximo o timeout, e o tempo de
        # uma conversa tem um limite previsível. Quem decide tentar de novo é o utilizador.
        self.client = groq.Groq(
            api_key=api_key,
            timeout=config.LLM_TIMEOUT_SECONDS if timeout is None else timeout,
            max_retries=0,
        )

    def chat(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                parallel_tool_calls=False,
                temperature=0,
                max_tokens=1000,  # os modelos de raciocínio gastam parte destes tokens a pensar
                **self.extra,
            )
        except groq.BadRequestError as error:
            if "tool_use_failed" in str(error):
                raise MalformedToolCall from error
            logger.error("Groq recusou o pedido (%s).", type(error).__name__)
            raise LLMUnavailable from error
        except groq.RateLimitError as error:
            logger.warning("Groq a limitar os pedidos.")
            try:
                retry_after = float(error.response.headers.get("retry-after", ""))
            except ValueError:
                retry_after = None
            raise LLMBusy(retry_after) from error
        except groq.APIError as error:
            # Só o tipo do erro: a mensagem pode incluir partes do pedido.
            logger.error("Groq indisponível (%s).", type(error).__name__)
            raise LLMUnavailable from error

        message = response.choices[0].message
        return LLMReply(
            content=message.content,
            tool_calls=[
                ToolCall(call.id, call.function.name, call.function.arguments)
                for call in message.tool_calls or []
            ],
            tokens=response.usage.total_tokens if response.usage else 0,
        )
