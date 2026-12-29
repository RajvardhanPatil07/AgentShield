"""Per-run request limits for the live model client."""

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelLimits:
    max_calls: int = 6
    max_input_bytes: int = 65_536
    max_output_tokens: int = 1_024

    def __post_init__(self):
        for name, value in vars(self).items():
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")


class ModelRun:
    def __init__(self, client, model, limits, spend=None):
        self.client = client.with_options(max_retries=0)
        self.model = model
        self.limits = limits
        self.spend = spend
        self.calls = 0
        self.input_bytes = 0
        self.reported_calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    async def complete(self, **options):
        if self.calls >= self.limits.max_calls:
            raise ValueError("Model call limit reached")
        prompt = {key: options[key] for key in ("messages", "tools") if key in options}
        size = len(json.dumps(prompt, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if size > self.limits.max_input_bytes:
            raise ValueError("Model input byte limit exceeded")
        reservation = self.spend.reserve(self.limits.max_output_tokens) if self.spend else None
        self.calls += 1
        self.input_bytes += size
        reply = await self.client.chat.completions.create(
            model=self.model, max_tokens=self.limits.max_output_tokens, **options
        )
        if self.spend:
            self.spend.settle(reservation, reply.usage, self.limits.max_output_tokens)
        if reply.usage:
            self.reported_calls += 1
            self.prompt_tokens += reply.usage.prompt_tokens
            self.completion_tokens += reply.usage.completion_tokens
        return reply

    def usage(self):
        return {
            "attempted_calls": self.calls,
            "input_bytes": self.input_bytes,
            "calls_with_token_usage": self.reported_calls,
            "reported_prompt_tokens": self.prompt_tokens,
            "reported_completion_tokens": self.completion_tokens,
        }


def model_host(url: str) -> str:
    """Validate an operator-selected endpoint before attaching credentials."""
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (
            host
            and parsed.port != 0
            and not parsed.netloc.endswith(":")
            and parsed.username is None
            and not parsed.query
            and not parsed.fragment
            and not any(char.isspace() or char == "\\" for char in url)
            and (
                parsed.scheme == "https"
                or (parsed.scheme == "http" and host in {"localhost", "127.0.0.1", "::1"})
            )
        ):
            return host
    except ValueError:
        pass
    raise ValueError(
        "Use an HTTPS model endpoint or loopback HTTP, without embedded credentials, query or fragment"
    )
