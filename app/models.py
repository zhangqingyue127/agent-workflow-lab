from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI

from .config import ModelConfig
from .contracts import ModelResult


class ChatModel:
    def __init__(self, config: ModelConfig):
        headers = {"X-Tracking-ID": config.tracking_id} if config.tracking_id else None
        self.config = config
        self.client = OpenAI(
            base_url=config.base_url,
            api_key=config.api_key,
            timeout=600.0,
            max_retries=0,
            default_headers=headers,
        )

    def ask(self, system: str, user: str, max_tokens: int | None = None) -> ModelResult:
        request: dict[str, Any] = {
            "model": self.config.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "stream": False,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if self.config.disable_thinking:
            request["extra_body"] = {"thinking": {"type": "disabled"}}
        if "Return JSON only" in system or "JSON object only" in system:
            request["response_format"] = {"type": "json_object"}
        response = self.client.chat.completions.create(**request)
        usage = response.usage
        return ModelResult(
            text=(response.choices[0].message.content or "").strip(),
            model=self.config.model,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


class OpenAIResponsesModel:
    """OpenAI 官方 Responses API 适配器，用作 Leader 后备。"""

    def __init__(self, config: ModelConfig):
        self.config = config
        self.client = OpenAI(base_url=config.base_url, api_key=config.api_key, timeout=600.0, max_retries=0)

    def ask(self, system: str, user: str, max_tokens: int | None = None) -> ModelResult:
        request = dict(
            model=self.config.model,
            instructions=system,
            input=user,
            store=False,
        )
        if max_tokens is not None:
            request["max_output_tokens"] = max_tokens
        response = self.client.responses.create(**request)
        usage = response.usage
        return ModelResult(
            text=(response.output_text or "").strip(),
            model=f"openai:{self.config.model}",
            prompt_tokens=getattr(usage, "input_tokens", 0) or 0,
            completion_tokens=getattr(usage, "output_tokens", 0) or 0,
        )


class LeaderRouter:
    def __init__(self, primary: ChatModel, fallback: OpenAIResponsesModel | None = None):
        self.primary = primary
        self.fallback = fallback

    def ask(self, system: str, user: str, require_json: bool = False) -> ModelResult:
        primary_error: Exception | None = None
        try:
            result = self.primary.ask(system, user)
            if require_json:
                parse_json_object(result.text)
            return result
        except Exception as exc:
            primary_error = exc
        if self.fallback is None:
            raise RuntimeError(f"DeepSeek Leader 失败且未配置 GPT 后备：{primary_error}") from primary_error
        result = self.fallback.ask(system, user)
        if require_json:
            parse_json_object(result.text)
        return result


def parse_json_object(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("模型没有返回 JSON 对象")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("模型 JSON 顶层必须是对象")
    return data
