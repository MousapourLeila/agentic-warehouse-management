from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any, Iterable, List, Mapping

import requests

from .logging import get_logger, log_event

try:
    import google.generativeai as genai  # type: ignore[import]
except ImportError:  # pragma: no cover - handled at runtime
    genai = None  # type: ignore[assignment]

try:
    from openai import OpenAI  # type: ignore[import]
except ImportError:  # pragma: no cover - handled at runtime
    OpenAI = None  # type: ignore[assignment]


logger = get_logger(__name__)


@dataclass
class LLMConfig:
    """Configuration for the generic LLM client."""

    provider: str = os.getenv(
        "LLM_PROVIDER", "gemini"
    )  # gemini | openai | local | mock
    model: str | None = os.getenv("LLM_MODEL")


class LLMClient:
    """Provider-agnostic chat client with a simple, unified interface.

    Supported providers:
    - gemini (default): via `google-generativeai` and `GEMINI_API_KEY` env var.
    - openai: via `openai` package and `OPENAI_API_KEY` env var.
    - local: HTTP endpoint exposing an OpenAI-style chat API (e.g. `local_llm/server.py`).
    - mock: returns deterministic fake responses for offline testing.
    """

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig()
        provider = self.config.provider.lower()
        self._provider = provider

        if provider == "gemini":
            self._init_gemini()
        elif provider == "openai":
            self._init_openai()
        elif provider == "local":
            self._init_local()
        elif provider == "mock":
            # No network, no API key – good for demos without credentials.
            log_event(logger, event="llm_mock_mode_enabled")
        else:
            raise RuntimeError(f"Unsupported LLM_PROVIDER '{self.config.provider}'.")

    # --- Provider initialisation -------------------------------------------------

    def _init_gemini(self) -> None:
        api_key = os.getenv("GEMINI_API_KEY")
        # Default to a model with its own free-tier quota (avoid sharing gemini-3-flash 20/day).
        model = self.config.model or "models/gemini-flash-latest"

        if genai is None:
            raise RuntimeError(
                "google-generativeai package is not installed. "
                "Install it to use the Gemini backend."
            )
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set in the environment. "
                "Create a free-tier key in your Google AI Studio account and export it."
            )

        genai.configure(api_key=api_key)
        self._gemini_model = genai.GenerativeModel(model)

    def _init_openai(self) -> None:
        if OpenAI is None:
            raise RuntimeError(
                "openai package is not installed. "
                "Install it to use the OpenAI backend."
            )

        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set in the environment.")

        model = self.config.model or os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
        self._openai_model = model
        self._openai_client = OpenAI(api_key=api_key)

    def _init_local(self) -> None:
        """Configure a simple HTTP-based local backend.

        Expected environment variables:
        - LOCAL_LLM_ENDPOINT (optional): base URL, default http://127.0.0.1:8001/v1/chat/completions
        """
        self._local_endpoint = os.getenv(
            "LOCAL_LLM_ENDPOINT", "http://127.0.0.1:8001/v1/chat/completions"
        )

    # --- Public chat API ---------------------------------------------------------

    def chat(
        self,
        *,
        messages: Iterable[Mapping[str, Any]],
        tools: List[Mapping[str, Any]] | None = None,
        tool_choice: str | Mapping[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> Mapping[str, Any]:
        """Call the underlying model and normalize the response shape.

        The returned dict always has:
            response["choices"][0]["message"]["content"] -> str
        """
        # Compute a small, provider-agnostic preview of the last user message.
        msgs_list = list(messages)
        last_user = ""
        for m in reversed(msgs_list):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))[:200]
                break

        if self._provider == "gemini":
            return self._chat_gemini(
                messages=msgs_list, temperature=temperature, _preview=last_user
            )
        if self._provider == "openai":
            return self._chat_openai(
                messages=msgs_list,
                tools=tools,
                tool_choice=tool_choice,
                temperature=temperature,
                _preview=last_user,
            )
        if self._provider == "local":
            return self._chat_local(messages=msgs_list, _preview=last_user)
        # mock
        return self._chat_mock(messages=msgs_list)

    # --- Provider-specific implementations --------------------------------------

    def _chat_gemini(
        self,
        *,
        messages: Iterable[Mapping[str, Any]],
        temperature: float,
        _preview: str = "",
    ) -> Mapping[str, Any]:
        """Gemini backend using google-generativeai.

        We keep it simple and just serialize the conversation into a single prompt.
        Tools are expressed to the model in the system prompt already, so we don't
        need native "tool" integration here.
        """
        log_event(
            logger,
            event="llm_request",
            details={
                "provider": "gemini",
                "model": getattr(self, "_gemini_model", None).__class__.__name__,
                "last_user_preview": _preview,
            },
        )

        # Flatten messages into a simple text transcript.
        parts: List[str] = []
        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")
            parts.append(f"{role.upper()}: {content}")
        prompt = "\n".join(parts)

        max_retries = 3
        last_exc = None
        for attempt in range(max_retries):
            try:
                response = self._gemini_model.generate_content(
                    prompt, generation_config={"temperature": temperature}
                )
                text = response.text or ""
                log_event(
                    logger,
                    event="llm_response",
                    details={
                        "provider": "gemini",
                        "chars": len(text),
                        "response_preview": text[:200],
                    },
                )
                return {
                    "choices": [
                        {
                            "message": {
                                "content": text,
                            }
                        }
                    ]
                }
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                is_429 = "429" in err_str or "quota" in err_str.lower()
                if is_429 and attempt < max_retries - 1:
                    # Parse "Please retry in 23.595619649s" or use 30s default
                    delay = 30
                    match = re.search(
                        r"retry in (\d+(?:\.\d+)?)\s*s", err_str, re.IGNORECASE
                    )
                    if match:
                        delay = max(1, min(60, int(float(match.group(1)) + 1)))
                    log_event(
                        logger,
                        event="llm_rate_limit",
                        details={"attempt": attempt + 1, "retry_after_sec": delay},
                        msg="Gemini rate limit (429); retrying after delay.",
                    )
                    time.sleep(delay)
                else:
                    raise

        raise last_exc  # type: ignore[misc]

    def _chat_openai(
        self,
        *,
        messages: Iterable[Mapping[str, Any]],
        tools: List[Mapping[str, Any]] | None,
        tool_choice: str | Mapping[str, Any] | None,
        temperature: float,
        _preview: str = "",
    ) -> Mapping[str, Any]:
        log_event(
            logger,
            event="llm_request",
            details={
                "provider": "openai",
                "model": self._openai_model,
                "last_user_preview": _preview,
            },
        )

        response = self._openai_client.chat.completions.create(
            model=self._openai_model,
            messages=list(messages),
            tools=tools,
            tool_choice=tool_choice,
            temperature=temperature,
        )

        text = response.choices[0].message.content or ""  # type: ignore[assignment]

        log_event(
            logger,
            event="llm_response",
            details={
                "provider": "openai",
                "id": response.id,
                "chars": len(text),
                "response_preview": text[:200],
                "usage": response.usage.model_dump() if hasattr(response.usage, "model_dump") else None,  # type: ignore[union-attr]
            },
        )

        return {
            "choices": [
                {
                    "message": {
                        "content": text,
                    }
                }
            ]
        }

    def _chat_mock(self, *, messages: Iterable[Mapping[str, Any]]) -> Mapping[str, Any]:
        """Offline mock backend with context-aware deterministic JSON."""
        last_user = ""
        system_hint = ""
        for m in messages:
            role = m.get("role", "")
            content = str(m.get("content", ""))
            if role == "system":
                system_hint += content
            if role == "user":
                last_user = content

        combined = (system_hint + "\n" + last_user).lower()
        content: str

        if "routing classifier" in combined or "classify" in combined and "workflow" in combined:
            workflow = "unknown"
            intent = "unknown"
            if "low stock" in combined and "restock" in combined:
                workflow, intent = "restock_low_stock", "mixed"
            elif "pending order" in combined:
                workflow, intent = "process_pending_orders", "fulfillment"
            elif "operations report" in combined or "utilization" in combined:
                workflow, intent = "operations_report", "reporting"
            elif "rebalance" in combined:
                workflow, intent = "rebalance_inventory", "inventory"
            elif "low stock" in combined or "inventory" in combined:
                workflow, intent = "simple_inventory", "inventory"
            elif "order" in combined or "shipment" in combined:
                workflow, intent = "simple_fulfillment", "fulfillment"
            elif "report" in combined:
                workflow, intent = "simple_reporting", "reporting"
            content = (
                '{"intent": "' + intent + '", "workflow": "' + workflow
                + '", "confidence": 0.9, "notes": "mock triage"}'
            )
        elif "warehouse analytics planner" in combined or '"plan"' in combined:
            content = (
                '{"reasoning":"mock plan","plan":["list_warehouses",'
                '"get_warehouse_summaries","get_low_stock_reports","aggregate"]}'
            )
        elif "warehouse analyst" in combined or "senior warehouse operations" in combined:
            content = (
                "Mock summary: warehouse operations were analyzed using available "
                "inventory and fulfillment data. Key metrics and low-stock items are included."
            )
        else:
            fake_answer = (
                "Mock response for: "
                + last_user[:200].replace('"', "'")
            )
            content = '{"final_answer": "' + fake_answer + '"}'

        log_event(
            logger,
            event="llm_mock_response",
            details={"answer_preview": content[:120]},
        )

        return {"choices": [{"message": {"content": content}}]}

    def _chat_local(
        self, *, messages: Iterable[Mapping[str, Any]], _preview: str = ""
    ) -> Mapping[str, Any]:
        """HTTP backend for a local OpenAI-style chat endpoint.

        This is designed to talk to `local_llm/server.py` by default.
        """
        payload = {"messages": list(messages)}

        log_event(
            logger,
            event="llm_request",
            details={
                "provider": "local",
                "endpoint": self._local_endpoint,
                "last_user_preview": _preview,
            },
        )

        resp = requests.post(self._local_endpoint, json=payload, timeout=300)
        resp.raise_for_status()
        data = resp.json()

        choices = data.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            content = choices[0].get("content", "") or ""

        log_event(
            logger,
            event="llm_response",
            details={
                "provider": "local",
                "chars": len(content),
                "response_preview": content[:200],
            },
        )

        return {
            "choices": [
                {
                    "message": {
                        "content": content,
                    }
                }
            ]
        }
