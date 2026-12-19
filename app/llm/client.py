"""Model client: one `parse` call that returns a validated pydantic instance.

Every call, including refusals, cut-off replies and API errors, writes one `llm_calls` row in its
own short transaction, so a caller's rollback does not lose it.
"""

import asyncio
import logging
import time
from typing import Any, Literal, Protocol, TypeVar
from uuid import UUID

import anthropic
from anthropic import AsyncAnthropic
from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.db.models import LLMCall
from app.logs import without_messages

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Haiku 5.5 thinks adaptively before it answers; leave room for the thinking and the JSON.
DEFAULT_MAX_TOKENS = 8192

# A candidate is waiting and the interview row is locked, so live turns give up early. The SDK's
# own limits are far longer: 600 seconds per try and two retries.
INTERVIEW_DEADLINE_S = 20.0


class LLMError(Exception):
    """The model call did not produce a usable structured reply."""


class LLMRefused(LLMError):
    """The model declined to answer (stop reason "refusal")."""


class LLMConfigError(ValueError):
    """The model client is configured in a way that is not supported."""


class FakeScriptError(AssertionError):
    """A test's FakeLLM script does not match the calls made."""


def _where(err: ValidationError) -> str:
    """Where a reply is wrong and how, never what it says: it can repeat the candidate's words."""
    found = err.errors(include_url=False, include_context=False, include_input=False)
    places = [f"{'.'.join(map(str, e['loc'])) or 'reply'} ({e['type']})" for e in found]
    more = f" and {len(places) - 5} more" if len(places) > 5 else ""
    return ", ".join(places[:5]) + more


def _named(err: Exception) -> str:
    """An error of the API by status, type and request id. Its message can quote the request."""
    if not isinstance(err, anthropic.APIStatusError):
        return str(err)  # the SDK's own fixed texts
    return f"{type(err).__name__} {err.status_code}, {err.type}, request {err.request_id}"


class LLMClient(Protocol):
    async def parse(
        self,
        *,
        purpose: str,
        system: str,
        messages: list[dict],
        schema: type[T],
        effort: str = "low",
        interview_id: UUID | None = None,
    ) -> T: ...


class AnthropicLLM:
    def __init__(
        self,
        *,
        model: str,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: Any | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        deadline_s: float | None = None,
    ) -> None:
        """`deadline_s` limits a whole call, the SDK's retries included. None means no limit."""
        self.model = model
        self.deadline_s = deadline_s
        self._sessionmaker = sessionmaker
        self._max_tokens = max_tokens
        # Built on first use so startup without credentials does not crash.
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            # Zero-argument client: picks up `ant auth login` locally, ANTHROPIC_API_KEY in Docker.
            self._client = AsyncAnthropic()
        return self._client

    async def parse(
        self,
        *,
        purpose: str,
        system: str,
        messages: list[dict],
        schema: type[T],
        effort: str = "low",
        interview_id: UUID | None = None,
    ) -> T:
        started = time.monotonic()
        usage: Any = None
        stop_reason: str | None = None
        try:
            # messages.parse validates every text block before returning, even on a cut-off or
            # refused reply, and would raise without usage. So ask for the raw message, read
            # usage and stop reason, and only then validate the text ourselves.
            request = self._get_client().messages.create(
                model=self.model,
                max_tokens=self._max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={
                    "effort": effort,
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(TypeAdapter(schema).json_schema()),
                    },
                },
            )
            response = await asyncio.wait_for(request, self.deadline_s)
            usage = response.usage
            stop_reason = response.stop_reason
            if stop_reason == "refusal":
                raise LLMRefused(f"{self.model} refused the {purpose} request")
            if stop_reason == "max_tokens":
                raise LLMError(
                    f"{purpose} reply was cut off at max_tokens={self._max_tokens}; "
                    "raise max_tokens or shorten the request"
                )
            text = "".join(b.text for b in response.content if b.type == "text")
            if not text.strip():
                raise LLMError(f"{purpose} reply had no structured output (stop: {stop_reason})")
            try:
                return schema.model_validate_json(text)
            except ValidationError as err:
                raise LLMError(
                    f"{purpose} reply did not match {schema.__name__}: {_where(err)}"
                ) from None  # the error quotes the reply
        except LLMError:
            raise
        except asyncio.CancelledError:  # the caller's own time was up
            stop_reason = "cancelled"
            raise
        except TimeoutError as err:
            stop_reason = "error:TimeoutError"
            raise LLMError(f"{purpose} model call took longer than {self.deadline_s} s") from err
        except (anthropic.AnthropicError, TypeError) as err:
            if isinstance(err, TypeError) and "authentication" not in str(err).lower():
                raise  # a bug of ours, not a model failure
            stop_reason = f"error:{type(err).__name__}"
            raise LLMError(f"{purpose} model call failed: {_named(err)}") from err
        finally:
            await self._log(
                purpose=purpose,
                interview_id=interview_id,
                usage=usage,
                stop_reason=stop_reason,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

    async def _log(self, *, purpose, interview_id, usage, stop_reason, duration_ms) -> None:
        try:
            async with self._sessionmaker() as s, s.begin():
                s.add(
                    LLMCall(
                        interview_id=interview_id,
                        purpose=purpose,
                        model=self.model,
                        input_tokens=getattr(usage, "input_tokens", 0) or 0,
                        output_tokens=getattr(usage, "output_tokens", 0) or 0,
                        cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
                        cache_creation_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
                        duration_ms=duration_ms,
                        stop_reason=stop_reason,
                    )
                )
        except Exception as err:
            # Losing a usage row must not break the interview.
            log.error("could not record llm_calls row for %s", purpose,
                      exc_info=without_messages(err))  # fmt: skip


class FakeLLM:
    """Replays a scripted list of schema instances or exceptions, in order."""

    def __init__(self, script: list[BaseModel | Exception]) -> None:
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def parse(
        self,
        *,
        purpose: str,
        system: str,
        messages: list[dict],
        schema: type[T],
        effort: str = "low",
        interview_id: UUID | None = None,
    ) -> T:
        self.calls.append(
            dict(
                purpose=purpose,
                system=system,
                messages=messages,
                schema=schema,
                effort=effort,
                interview_id=interview_id,
            )  # fmt: skip
        )
        if not self._script:
            raise FakeScriptError(
                f"FakeLLM script ran out at call {len(self.calls)} (purpose={purpose!r})"
            )
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        if not isinstance(item, schema):
            raise FakeScriptError(
                f"FakeLLM call {len(self.calls)} (purpose={purpose!r}) wants {schema.__name__} "
                f"but the script has {type(item).__name__}"
            )
        return item


def build_llm(
    kind: Literal["interview", "scoring", "ingest"],
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    settings: Settings | None = None,
    client: Any | None = None,
) -> AnthropicLLM:
    """Build the client for one kind of work, with its model name read from settings."""
    settings = settings or get_settings()
    if settings.llm_provider != "anthropic":
        raise LLMConfigError(
            f"LLM_PROVIDER={settings.llm_provider!r} is not supported; only 'anthropic' is built"
        )
    model = {
        "interview": settings.interview_model,
        "scoring": settings.scoring_model,
        "ingest": settings.ingest_model,
    }[kind]
    return AnthropicLLM(
        model=model,
        sessionmaker=sessionmaker,
        client=client,
        deadline_s=INTERVIEW_DEADLINE_S if kind == "interview" else None,
    )
