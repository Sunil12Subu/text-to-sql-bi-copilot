"""Talking to Claude, with STRUCTURED OUTPUT.

Instead of asking for free text and hoping the SQL is in there somewhere, we give Claude a
Pydantic model. The API constrains the reply to that JSON shape and the SDK validates it,
so we always get e.g. SqlDraft(can_answer=True, sql="SELECT ...", ...).

The agent depends on the small `LLM` protocol below, not on Anthropic directly. Tests plug in
a fake LLM: free, instant and repeatable. CI never calls the real API.
"""

from dataclasses import dataclass
from typing import Protocol, TypeVar

from anthropic import Anthropic, APIConnectionError, APIStatusError
from pydantic import BaseModel, Field

from bi_copilot.config import get_settings


class SqlDraft(BaseModel):
    """What the model returns when asked to write SQL."""

    can_answer: bool = Field(description="False if the data cannot answer the question")
    sql: str = Field(description="One T-SQL SELECT statement, or empty if can_answer is false")
    explanation: str = Field(description="One plain-English sentence: what the query does")
    assumptions: list[str] = Field(
        description="Interpretations made, e.g. 'Coimbatore = district + city police'")


class Answer(BaseModel):
    """What the model returns when asked to explain query results."""

    answer: str = Field(description="Direct answer in 1-3 sentences, with the key numbers")
    caveats: list[str] = Field(description="Data caveats the user must know (can be empty)")


T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model call failed or its reply was unusable (e.g. cut off). The agent may retry."""


class LLM(Protocol):
    def ask(self, system: str, prompt: str, schema: type[T]) -> T: ...


@dataclass
class Usage:
    """Running token count, to keep an eye on cost."""

    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0


class ClaudeLLM:
    # Generous on purpose: you pay only for tokens actually generated, and complex questions
    # (multi-step rates, CTEs) can need a long reply. Too small -> the JSON is cut off.
    def __init__(self, model: str | None = None, max_tokens: int = 8000):
        settings = get_settings()
        if settings.anthropic_api_key is None:
            raise RuntimeError("ANTHROPIC_API_KEY is not set in .env")
        self.client = Anthropic(api_key=settings.anthropic_api_key.get_secret_value())
        self.model = model or settings.llm_model
        self.max_tokens = max_tokens
        self.usage = Usage()

    def ask(self, system: str, prompt: str, schema: type[T]) -> T:
        try:
            response = self.client.messages.parse(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=schema,
            )
        except APIStatusError as e:
            if e.status_code in (401, 403):      # bad or missing API key: retrying cannot help
                raise
            raise LLMError(f"API error {e.status_code}") from e
        except APIConnectionError as e:
            raise LLMError("Could not reach the Claude API") from e
        self.usage.calls += 1
        self.usage.input_tokens += response.usage.input_tokens
        self.usage.output_tokens += response.usage.output_tokens
        if response.stop_reason == "max_tokens":
            raise LLMError("Reply was cut off at the token limit. Write a shorter query.")
        if response.parsed_output is None:
            raise LLMError(f"No structured output (stop_reason={response.stop_reason})")
        return response.parsed_output
