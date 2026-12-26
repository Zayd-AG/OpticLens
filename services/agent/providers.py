"""Provider-neutral chat/tool interface and three HTTP adapters.

Only normalized replies cross into the investigation controller. Credentials
are read from environment variables and never included in transcripts.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol
from urllib.request import Request, urlopen
from urllib.parse import urlparse


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    model: str
    endpoint: str
    timeout_seconds: int = 30
    max_output_tokens: int = 800
    max_total_tokens: int = 6000
    input_usd_per_million: float | None = None
    output_usd_per_million: float | None = None
    context_tokens: int = 8192
    temperature: float = 0.0
    seed: int = 1

    def __post_init__(self):
        if self.provider not in {"openai", "anthropic", "ollama"} or not self.model:
            raise ValueError("provider and model required")
        if not (1 <= self.timeout_seconds <= 120 and 64 <= self.max_output_tokens <= 4096
                and self.max_output_tokens <= self.max_total_tokens <= 50000):
            raise ValueError("invalid model budget")
        if any(x is not None and x < 0 for x in
               (self.input_usd_per_million, self.output_usd_per_million)):
            raise ValueError("invalid model price")
        if not (2048 <= self.context_tokens <= 40960 and 0 <= self.temperature <= 2
                and 0 <= self.seed <= 2**31-1):
            raise ValueError("invalid context or temperature")


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ModelReply:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class ProviderIncomplete(ValueError):
    def __init__(self, message: str, input_tokens: int, output_tokens: int):
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class Provider(Protocol):
    config: ModelConfig

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply: ...


Transport = Callable[[str, dict[str, str], dict[str, Any], int], dict[str, Any]]


def http_transport(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int) -> dict[str, Any]:
    request = Request(url, json.dumps(body).encode(),
                      {**headers, "Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("model response exceeds size limit")
    return json.loads(raw)


def _calls(items: list[dict[str, Any]]) -> tuple[ToolCall, ...]:
    calls = []
    for item in items:
        function = item.get("function", {})
        args = function.get("arguments", {})
        if isinstance(args, str):
            args = json.loads(args)
        if not isinstance(args, dict):
            raise ValueError("tool arguments must be a JSON object")
        calls.append(ToolCall(str(item.get("id", "")), str(function.get("name", "")), args))
    return tuple(calls)


class OpenAICompatibleProvider:
    def __init__(self, config: ModelConfig, transport: Transport = http_transport):
        self.config, self.transport = config, transport

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        key = os.getenv("OPTITRACE_OPENAI_API_KEY", "")
        if not key:
            raise RuntimeError("OPTITRACE_OPENAI_API_KEY is not configured")
        body = {"model": self.config.model, "messages": messages,
                "max_completion_tokens": self.config.max_output_tokens, "stream": False,
                "store": False}
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        response = self.transport(self.config.endpoint, {"Authorization": f"Bearer {key}"},
                                  body, self.config.timeout_seconds)
        choice = response["choices"][0]
        if choice.get("finish_reason") in {"length", "content_filter"}:
            raise ValueError("model output incomplete")
        message = choice["message"]
        usage = response.get("usage") or {}
        return ModelReply(message.get("content") or "", _calls(message.get("tool_calls") or []),
                          int(usage.get("prompt_tokens") or 0),
                          int(usage.get("completion_tokens") or 0),
                          response.get("model") or self.config.model)


class AnthropicProvider:
    def __init__(self, config: ModelConfig, transport: Transport = http_transport):
        self.config, self.transport = config, transport

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        key = os.getenv("OPTITRACE_ANTHROPIC_API_KEY", "")
        if not key:
            raise RuntimeError("OPTITRACE_ANTHROPIC_API_KEY is not configured")
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        converted = []
        for message in messages:
            role = message["role"]
            if role == "system":
                continue
            if role == "tool":
                block = {"type": "tool_result", "tool_use_id": message["tool_call_id"],
                         "content": message["content"]}
                if converted and converted[-1]["role"] == "user" and isinstance(converted[-1]["content"], list):
                    converted[-1]["content"].append(block)
                else:
                    converted.append({"role": "user", "content": [block]})
            elif message.get("tool_calls"):
                blocks = []
                if message.get("content"):
                    blocks.append({"type": "text", "text": message["content"]})
                blocks.extend({"type": "tool_use", "id": t["id"],
                               "name": t["function"]["name"],
                               "input": json.loads(t["function"]["arguments"])}
                              for t in message["tool_calls"])
                converted.append({"role": "assistant", "content": blocks})
            else:
                converted.append({"role": role, "content": message["content"]})
        body = {"model": self.config.model, "max_tokens": self.config.max_output_tokens,
                "system": system, "messages": converted}
        if tools:
            body["tools"] = [{"name": t["name"], "description": t["description"],
                              "input_schema": t["parameters"]} for t in tools]
        response = self.transport(self.config.endpoint,
            {"x-api-key": key, "anthropic-version": "2023-06-01"}, body,
            self.config.timeout_seconds)
        if response.get("stop_reason") == "max_tokens":
            raise ValueError("model output incomplete")
        blocks = response.get("content") or []
        calls = tuple(ToolCall(x["id"], x["name"], x.get("input") or {})
                      for x in blocks if x.get("type") == "tool_use")
        content = "\n".join(x.get("text", "") for x in blocks if x.get("type") == "text")
        usage = response.get("usage") or {}
        return ModelReply(content, calls, int(usage.get("input_tokens") or 0),
                          int(usage.get("output_tokens") or 0),
                          response.get("model") or self.config.model)


OLLAMA_REPORT_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "ranked_hypotheses": {"type": "array", "minItems": 1, "maxItems": 3,
            "items": {"type": "object", "additionalProperties": False,
                "properties": {
                    "rank": {"type": "integer"},
                    "cause_code": {"type": "string"},
                    "supporting_evidence": {"type": "array", "maxItems": 3,
                                            "items": {"type": "string"}},
                    "contradictory_evidence": {"type": "array", "maxItems": 2,
                                               "items": {"type": "string"}},
                    "uncertainty": {"type": "string", "enum":
                        ["low", "moderate", "high", "insufficient"]}},
                "required": ["rank", "cause_code", "supporting_evidence",
                             "contradictory_evidence", "uncertainty"]}},
        "missing_information": {"type": "array", "maxItems": 3,
                                "items": {"type": "string"}},
        "recommended_verification_tests": {"type": "array", "maxItems": 3,
                                            "items": {"type": "string"}},
        "proposed_maintenance_actions": {"type": "array", "maxItems": 2, "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"action_code": {"type": "string"},
                           "evidence_refs": {"type": "array", "maxItems": 3,
                                             "items": {"type": "string"}}},
            "required": ["action_code", "evidence_refs"]}},
    },
    "required": ["ranked_hypotheses", "missing_information",
                 "recommended_verification_tests", "proposed_maintenance_actions"],
}


class OllamaProvider:
    def __init__(self, config: ModelConfig, transport: Transport = http_transport):
        self.config, self.transport = config, transport

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        call_names = {call["id"]: call["function"]["name"]
                      for m in messages for call in m.get("tool_calls", [])}
        converted = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                converted.append({"role": "assistant", "content": m.get("content") or "",
                    "tool_calls": [{"function": {"name": c["function"]["name"],
                        "arguments": json.loads(c["function"]["arguments"])}}
                        for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                converted.append({"role": "tool", "content": m["content"],
                                  "tool_name": call_names[m["tool_call_id"]]})
            else:
                converted.append({"role": m["role"], "content": m["content"]})
        body = {"model": self.config.model, "messages": converted, "stream": False,
                "think": False, "keep_alive": "5m",
                "options": {"num_predict": self.config.max_output_tokens,
                            "num_ctx": self.config.context_tokens,
                            "temperature": self.config.temperature,
                            "seed": self.config.seed}}
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        else:
            body["format"] = OLLAMA_REPORT_SCHEMA
        response = self.transport(self.config.endpoint, {}, body,
                                  self.config.timeout_seconds)
        message = response["message"]
        if response.get("done_reason") == "length":
            raise ProviderIncomplete("Ollama output reached token limit",
                int(response.get("prompt_eval_count") or 0),
                int(response.get("eval_count") or 0))
        calls = tuple(ToolCall(call.id or f"ollama-{index}", call.name, call.arguments)
                      for index, call in enumerate(_calls(message.get("tool_calls") or [])))
        return ModelReply(message.get("content") or "", calls,
                          int(response.get("prompt_eval_count") or 0),
                          int(response.get("eval_count") or 0),
                          response.get("model") or self.config.model)


class MockProvider:
    def __init__(self, replies: list[ModelReply], config: ModelConfig | None = None):
        self.replies = list(replies)
        self.config = config or ModelConfig("ollama", "mock", "mock://local")
        self.requests: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        self.requests.append((list(messages), list(tools)))
        if not self.replies:
            raise RuntimeError("mock response queue exhausted")
        return self.replies.pop(0)


def from_environment() -> Provider:
    provider = os.getenv("OPTITRACE_MODEL_PROVIDER", "ollama").lower()
    model = os.getenv("OPTITRACE_MODEL_NAME", "qwen3:14b")
    endpoints = {"openai": "https://api.openai.com/v1/chat/completions",
                 "anthropic": "https://api.anthropic.com/v1/messages",
                 "ollama": "http://127.0.0.1:11434/api/chat"}
    if provider not in endpoints:
        raise RuntimeError("configure OPTITRACE_MODEL_PROVIDER")
    if provider == "openai" and not os.getenv("OPTITRACE_OPENAI_API_KEY"):
        raise RuntimeError("OPTITRACE_OPENAI_API_KEY is not configured")
    if provider == "anthropic" and not os.getenv("OPTITRACE_ANTHROPIC_API_KEY"):
        raise RuntimeError("OPTITRACE_ANTHROPIC_API_KEY is not configured")
    endpoint = os.getenv("OPTITRACE_MODEL_ENDPOINT") or endpoints[provider]
    if provider == "ollama":
        parsed = urlparse(endpoint)
        if not (parsed.scheme == "http" and parsed.hostname in
                {"127.0.0.1", "localhost", "host.docker.internal"} and
                parsed.port == 11434 and parsed.path == "/api/chat" and
                not parsed.username and not parsed.password and not parsed.query and
                not parsed.fragment):
            raise ValueError("Ollama endpoint must be local host:11434/api/chat")
    config = ModelConfig(provider, model, endpoint,
        int(os.getenv("OPTITRACE_MODEL_TIMEOUT_SECONDS", "90")),
        int(os.getenv("OPTITRACE_MODEL_MAX_OUTPUT_TOKENS", "1024")),
        int(os.getenv("OPTITRACE_MODEL_MAX_TOTAL_TOKENS", "20000")),
        float(os.environ["OPTITRACE_MODEL_INPUT_USD_PER_MILLION"])
        if os.getenv("OPTITRACE_MODEL_INPUT_USD_PER_MILLION") else None,
        float(os.environ["OPTITRACE_MODEL_OUTPUT_USD_PER_MILLION"])
        if os.getenv("OPTITRACE_MODEL_OUTPUT_USD_PER_MILLION") else None,
        int(os.getenv("OPTITRACE_MODEL_CONTEXT_TOKENS", "8192")),
        float(os.getenv("OPTITRACE_MODEL_TEMPERATURE", "0")),
        int(os.getenv("OPTITRACE_MODEL_SEED", "1")))
    return {"openai": OpenAICompatibleProvider,
            "anthropic": AnthropicProvider,
            "ollama": OllamaProvider}[provider](config)
