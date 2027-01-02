"""Model access: a tiny client interface, the ADK/Gemini implementation, and validated JSON output.

Tests inject a fake ModelClient, so nothing here touches the network unless AdkModelClient is used.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from .config import AiConfig

APP_NAME = "cobolstudio"
TIMEOUT_S = 60.0  # one agent turn, tool calls included


class AiOutputError(RuntimeError):
    """The model did not return valid structured output, even after one retry."""


class AiUpstreamError(RuntimeError):
    """The model service failed (network, quota, auth). Details are not exposed to API users.

    `transient` marks failures worth a retry after a pause: HTTP 429 / 5xx and timeouts.
    """

    def __init__(self, message: str, *, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


_TRANSIENT_STATUS = {429, 500, 502, 503, 504}


def is_transient(exc: BaseException) -> bool:
    """True for timeouts and retryable HTTP statuses (google-genai `.code` or LiteLLM `.status_code`)."""
    if isinstance(exc, TimeoutError):
        return True
    code = getattr(exc, "code", None)
    if not isinstance(code, int):
        code = getattr(exc, "status_code", None)
    return isinstance(code, int) and code in _TRANSIENT_STATUS


class ModelClient(Protocol):
    def generate(
        self, *, agent: str, instruction: str, prompt: str, tools: list[Callable[..., Any]]
    ) -> str: ...


class AdkModelClient:
    """Runs one LlmAgent turn through Google ADK and returns the final text. Needs GEMINI_API_KEY."""

    def __init__(self, config: AiConfig) -> None:
        self._config = config

    def generate(self, *, agent: str, instruction: str, prompt: str, tools: list[Callable[..., Any]]) -> str:
        api_key = self._config.require_api_key()
        try:
            return asyncio.run(
                asyncio.wait_for(self._run(api_key, agent, instruction, prompt, tools), TIMEOUT_S)
            )
        except Exception as exc:
            raise AiUpstreamError(type(exc).__name__, transient=is_transient(exc)) from exc

    async def _run(
        self, api_key: str, agent: str, instruction: str, prompt: str, tools: list[Callable[..., Any]]
    ) -> str:
        from google.adk.agents import LlmAgent
        from google.adk.models.google_llm import Gemini
        from google.adk.runners import InMemoryRunner
        from google.genai import Client, types

        model: Any
        if self._config.base_url:
            from google.adk.models.lite_llm import LiteLlm

            # Roar AI: Gemini behind an OpenAI-compatible gateway; "openai/" picks LiteLLM's provider.
            model = LiteLlm(
                model=f"openai/{self._config.model}", api_base=self._config.base_url, api_key=api_key
            )
        else:
            # Pass our key explicitly: google-genai prefers GOOGLE_API_KEY over GEMINI_API_KEY.
            model = Gemini(model=self._config.model, client=Client(api_key=api_key))
        llm_agent = LlmAgent(name=agent, model=model, instruction=instruction, tools=tools)
        runner = InMemoryRunner(agent=llm_agent, app_name=APP_NAME)
        session = await runner.session_service.create_session(app_name=APP_NAME, user_id="studio")
        message = types.Content(role="user", parts=[types.Part(text=prompt)])
        text = ""
        async for event in runner.run_async(user_id="studio", session_id=session.id, new_message=message):
            if event.is_final_response() and event.content and event.content.parts:
                text = "".join(p.text or "" for p in event.content.parts)
        return text


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_object(text: str) -> Any:
    """Parse model text as JSON, tolerating a Markdown code fence or surrounding prose."""
    cleaned = _FENCE.sub("", text.strip())
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(cleaned[start : end + 1])


def generate_structured[T: BaseModel](
    client: ModelClient,
    model_cls: type[T],
    *,
    agent: str,
    instruction: str,
    prompt: str,
    tools: list[Callable[..., Any]],
) -> T:
    """Ask for JSON, validate with Pydantic, retry once with the error, then raise AiOutputError."""
    current = prompt
    last_error = ""
    for _ in range(2):
        raw = client.generate(agent=agent, instruction=instruction, prompt=current, tools=tools)
        try:
            return model_cls.model_validate(parse_json_object(raw))
        except (ValueError, ValidationError) as exc:
            last_error = str(exc)[:500]
            current = (
                f"{prompt}\n\nYour previous reply was invalid: {last_error}\n"
                "Reply again with ONLY the JSON object, no prose, no code fence."
            )
    raise AiOutputError(f"invalid model output after retry: {last_error}")
