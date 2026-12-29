"""Thin Claude client: structured JSON calls, cost ledger and a hard budget guard."""
from __future__ import annotations

import json
import re
import time

from pydantic import BaseModel, Field

from ..config import FALLBACK_MODELS, PRICES, ROOT, WEB_SEARCH_PRICE, Settings


class BudgetExceeded(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


class CallRecord(BaseModel):
    purpose: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write: int = 0
    cache_read: int = 0
    searches: int = 0
    cost: float = 0.0
    seconds: float = 0.0


class Ledger(BaseModel):
    calls: list[CallRecord] = Field(default_factory=list)

    @property
    def total(self) -> float:
        return round(sum(c.cost for c in self.calls), 4)


def _cost(model: str, usage) -> tuple[float, int]:
    p_in, p_out, p_cw, p_cr = PRICES.get(model, PRICES["claude-opus-5-5"])
    searches = 0
    stu = getattr(usage, "server_tool_use", None)
    if stu is not None:
        searches = getattr(stu, "web_search_requests", 0) or 0
    cost = (
        (usage.input_tokens or 0) * p_in
        + (usage.output_tokens or 0) * p_out
        + (usage.cache_creation_input_tokens or 0) * p_cw
        + (usage.cache_read_input_tokens or 0) * p_cr
    ) / 1_000_000 + searches * WEB_SEARCH_PRICE
    return cost, searches


def project_api_key() -> str | None:
    """ANTHROPIC_API_KEY from the project's .env file, if present.

    Takes precedence over the environment so CLARUM can use its own key
    without changing machine-wide settings.
    """
    env = ROOT / ".env"
    if not env.exists():
        return None
    for line in env.read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "ANTHROPIC_API_KEY" and value.strip():
            return value.strip().strip('"').strip("'")
    return None


def extract_json(text: str) -> dict:
    """Parse JSON from a model reply (plain JSON or a ```json block)."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        return json.loads(m.group(1))
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start : end + 1])
    raise LLMError("the model did not return JSON")


class LLM:
    def __init__(self, settings: Settings, ledger: Ledger):
        import anthropic  # takes seconds to load: not before the first question

        self.settings = settings
        self.ledger = ledger
        key = project_api_key()
        self.client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.last_thinking = ""  # summarized reasoning of the last call, shown as a trace

    def call(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        schema: dict | None = None,
        web_search: bool = False,
        model: str | None = None,
        max_tokens: int = 12000,
        think: bool = True,
        patience: float | None = None,
    ) -> dict:
        """One request. Returns parsed JSON. Raises BudgetExceeded before spending past the budget."""
        import anthropic

        if self.ledger.total >= self.settings.budget_usd:
            raise BudgetExceeded(
                f"Budget of ${self.settings.budget_usd:.2f} reached (spent ${self.ledger.total:.2f}). "
                "Raise it in the settings to continue."
            )
        model = model or self.settings.model
        kwargs: dict = dict(
            model=model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": self.settings.effort},
            thinking={"type": "adaptive", "display": "summarized"} if think else {"type": "disabled"},  # not every model can turn it off
        )
        if schema is not None:
            kwargs["output_config"]["format"] = {"type": "json_schema", "schema": schema}
        if patience is not None:
            kwargs["timeout"] = patience  # seconds a try may take; the library waits 10 minutes otherwise
        if web_search:
            kwargs["tools"] = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 3}]
        if self.settings.use_fallbacks and model in FALLBACK_MODELS:
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["fallbacks"] = "default"

        # everything sent so far; a paused answer is added to it
        messages: list = [{"role": "user", "content": user}]
        started = time.time()
        text_parts: list[str] = []
        thinking_parts: list[str] = []
        for _ in range(4):  # web search may pause a long turn
            try:
                if "betas" in kwargs:
                    resp = self.client.beta.messages.create(messages=messages, **kwargs)
                else:
                    resp = self.client.messages.create(messages=messages, **kwargs)
            except anthropic.AuthenticationError as e:
                raise LLMError("Anthropic authentication failed: set ANTHROPIC_API_KEY or run `ant auth login`.") from e
            except anthropic.RateLimitError as e:
                raise LLMError("Rate limited by the API after retries. Try again in a minute.") from e
            except anthropic.APIStatusError as e:
                raise LLMError(f"API error {e.status_code}: {e.message}") from e
            except anthropic.APIConnectionError as e:
                raise LLMError("Network error while calling the API.") from e

            # a fallback model may have answered, at its own price
            served_by = getattr(resp, "model", model) or model
            cost, searches = _cost(served_by if served_by in PRICES else model, resp.usage)
            u = resp.usage
            self.ledger.calls.append(CallRecord(
                purpose=purpose, model=served_by, input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                cache_write=u.cache_creation_input_tokens or 0, cache_read=u.cache_read_input_tokens or 0,
                searches=searches, cost=round(cost, 5), seconds=round(time.time() - started, 1),
            ))
            # checked after the bill: a failed answer costs too
            if resp.stop_reason == "refusal":
                raise LLMError("The model declined this request.")
            if resp.stop_reason == "max_tokens":
                raise LLMError("The model's answer was cut off (max_tokens). Try again or lower the effort.")
            text_parts += [b.text for b in resp.content if b.type == "text"]
            thinking_parts += [b.thinking for b in resp.content if b.type == "thinking" and getattr(b, "thinking", "")]
            if resp.stop_reason == "pause_turn":
                messages = [messages[0], {"role": "assistant", "content": resp.content}]
                continue
            break

        self.last_thinking = "\n".join(thinking_parts).strip()
        # with a schema the last block is the JSON; before it there may be remarks between searches
        text = "".join(text_parts) if schema is None else (text_parts[-1] if text_parts else "")
        try:
            return extract_json(text)
        except (json.JSONDecodeError, LLMError) as e:
            raise LLMError(f"Could not parse the model's JSON answer: {e}") from e
