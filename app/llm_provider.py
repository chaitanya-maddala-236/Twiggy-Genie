from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from typing import Any, Protocol

import httpx

logger = logging.getLogger("twiggy.llm")
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMProviderError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 502):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class LLMConfigurationError(LLMProviderError):
    pass


class LLMProvider(Protocol):
    """Server-side interface for text, streaming, tool calls, and tool results."""

    def generate_response(self, messages: list[dict[str, Any]]) -> dict[str, Any]: ...
    def stream_response(self, messages: list[dict[str, Any]]) -> Iterator[str]: ...
    def call_tools(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]: ...
    def handle_tool_results(
        self,
        messages: list[dict[str, Any]],
        assistant_message: dict[str, Any],
        tool_results: list[dict[str, str]],
    ) -> list[dict[str, Any]]: ...


class GroqProvider:
    """OpenAI-compatible Groq chat-completions client with server-only credentials."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GROQ_MODEL,
        base_url: str = DEFAULT_GROQ_BASE_URL,
        timeout_seconds: float = 35.0,
        connect_timeout_seconds: float = 8.0,
    ):
        if not api_key.strip():
            raise LLMConfigurationError(
                "LLM_NOT_CONFIGURED",
                "Groq is selected but GROQ_API_KEY is missing. Set GROQ_API_KEY in the server environment, or set LLM_PROVIDER=local to use deterministic local chat.",
                503,
            )
        if not model.strip():
            raise LLMConfigurationError("LLM_MODEL_NOT_CONFIGURED", "Set GROQ_MODEL to an active Groq tool-calling model.", 503)
        self._api_key = api_key.strip()
        self.model = model.strip()
        self.base_url = base_url.strip()
        self.timeout = httpx.Timeout(timeout_seconds, connect=connect_timeout_seconds)
        self.request_count = 0
        self.prompt_tokens = 0
        self.cached_prompt_tokens = 0
        self.completion_tokens = 0
        self.usage_reported = True
        self.reported_model: str | None = None

    @classmethod
    def from_environment(cls) -> "GroqProvider":
        try:
            timeout = float(os.getenv("GROQ_TIMEOUT_SECONDS", "35"))
            connect_timeout = float(os.getenv("GROQ_CONNECT_TIMEOUT_SECONDS", "8"))
        except ValueError as error:
            raise LLMConfigurationError("LLM_TIMEOUT_INVALID", "GROQ_TIMEOUT_SECONDS and GROQ_CONNECT_TIMEOUT_SECONDS must be numbers.", 503) from error
        if timeout <= 0 or connect_timeout <= 0:
            raise LLMConfigurationError("LLM_TIMEOUT_INVALID", "Groq timeouts must be greater than zero.", 503)
        return cls(
            api_key=os.getenv("GROQ_API_KEY", ""),
            model=os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL),
            base_url=os.getenv("GROQ_BASE_URL", DEFAULT_GROQ_BASE_URL),
            timeout_seconds=timeout,
            connect_timeout_seconds=connect_timeout,
        )

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = httpx.post(
                self.base_url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout,
            )
        except httpx.TimeoutException as error:
            raise LLMProviderError("LLM_TIMEOUT", "Groq did not respond before the configured timeout. Please retry.", 504) from error
        except httpx.HTTPError as error:
            raise LLMProviderError("LLM_NETWORK_ERROR", "Genie could not connect to Groq. Your cart and order remain unchanged.", 502) from error
        if response.status_code >= 400:
            if response.status_code == 401:
                message = "Groq rejected the configured credential. Check GROQ_API_KEY in the server secret store."
            elif response.status_code == 429:
                message = "Groq is rate-limiting requests. Please retry shortly."
            elif response.status_code in {400, 404}:
                message = "Groq rejected the model or request. Check GROQ_MODEL and tool-call compatibility."
            else:
                message = "Groq returned an error. Please retry shortly."
            raise LLMProviderError("LLM_PROVIDER_ERROR", message, 502)
        try:
            data = response.json()
            message = data["choices"][0]["message"]
            if not isinstance(message, dict):
                raise TypeError("The assistant message was not an object.")
            self.request_count += 1
            if isinstance(data.get("model"), str):
                self.reported_model = data["model"]
            usage = data.get("usage")
            if not isinstance(usage, dict):
                self.usage_reported = False
            else:
                prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
                completion = usage.get("completion_tokens", usage.get("output_tokens"))
                if isinstance(prompt, int) and isinstance(completion, int):
                    self.prompt_tokens += max(prompt, 0)
                    self.completion_tokens += max(completion, 0)
                    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
                    cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0
                    self.cached_prompt_tokens += max(cached, 0) if isinstance(cached, int) else 0
                else:
                    self.usage_reported = False
            return message
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMProviderError("LLM_RESPONSE_INVALID", "Groq returned an unreadable response. Please retry.", 502) from error

    def usage_snapshot(self) -> dict[str, Any]:
        return {
            "provider": "groq",
            "model": self.reported_model or self.model,
            "configured_model": self.model,
            "request_count": self.request_count,
            "usage_reported": self.usage_reported and self.request_count > 0,
            "input_tokens": self.prompt_tokens,
            "cached_input_tokens": min(self.cached_prompt_tokens, self.prompt_tokens),
            "output_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
        }

    def generate_response(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        return self._request({"model": self.model, "messages": messages, "temperature": 0.15, "max_tokens": 900})

    def call_tools(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        return self._request({
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.15,
            "max_tokens": 900,
        })

    def stream_response(self, messages: list[dict[str, Any]]) -> Iterator[str]:
        payload = {"model": self.model, "messages": messages, "temperature": 0.15, "max_tokens": 900, "stream": True}
        try:
            with httpx.stream(
                "POST",
                self.base_url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout,
            ) as response:
                if response.status_code >= 400:
                    if response.status_code == 401:
                        message = "Groq rejected the configured credential. Check GROQ_API_KEY in the server secret store."
                    elif response.status_code == 429:
                        message = "Groq is rate-limiting requests. Please retry shortly."
                    else:
                        message = "Groq returned an error while streaming. Please retry shortly."
                    raise LLMProviderError("LLM_PROVIDER_ERROR", message, 502)
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data_line = line[5:].strip()
                    if data_line == "[DONE]":
                        break
                    try:
                        event = json.loads(data_line)
                        content = event["choices"][0].get("delta", {}).get("content")
                    except (ValueError, KeyError, IndexError, TypeError) as error:
                        raise LLMProviderError("LLM_STREAM_INVALID", "Groq returned an unreadable stream event.", 502) from error
                    if content:
                        yield str(content)
        except LLMProviderError:
            raise
        except httpx.TimeoutException as error:
            raise LLMProviderError("LLM_TIMEOUT", "Groq did not respond before the configured timeout. Please retry.", 504) from error
        except httpx.HTTPError as error:
            raise LLMProviderError("LLM_NETWORK_ERROR", "Genie could not connect to Groq. Your cart and order remain unchanged.", 502) from error

    def handle_tool_results(
        self,
        messages: list[dict[str, Any]],
        assistant_message: dict[str, Any],
        tool_results: list[dict[str, str]],
    ) -> list[dict[str, Any]]:
        messages.append(assistant_message)
        messages.extend({
            "role": "tool",
            "tool_call_id": result["tool_call_id"],
            "content": result["content"],
        } for result in tool_results)
        return messages


def llm_provider_mode() -> str:
    mode = os.getenv("LLM_PROVIDER", "local").strip().lower()
    if mode not in {"local", "groq"}:
        raise LLMConfigurationError("LLM_PROVIDER_INVALID", "LLM_PROVIDER must be local or groq.", 503)
    return mode


def validate_llm_configuration() -> None:
    """Log agent setup issues without preventing standalone commerce/MCP startup."""
    try:
        mode = llm_provider_mode()
        if mode == "groq":
            provider = GroqProvider.from_environment()
            logger.info("Groq provider configured with model %s", provider.model)
        else:
            logger.info("LLM_PROVIDER=local. Chat uses deterministic local intent handling; set LLM_PROVIDER=groq and GROQ_API_KEY to enable Groq tool calling.")
    except LLMConfigurationError as error:
        logger.error("LLM configuration error [%s]: %s", error.code, error.message)
