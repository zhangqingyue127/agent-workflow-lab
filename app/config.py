from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class ModelConfig:
    name: str
    base_url: str
    api_key: str
    model: str
    tracking_id: str = ""
    disable_thinking: bool = False


@dataclass(frozen=True)
class Settings:
    leader: ModelConfig
    fallback_leader: ModelConfig | None
    worker: ModelConfig
    runtime_dir: Path
    max_source_chars: int
    max_download_bytes: int


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or value.startswith("请填入"):
        raise ValueError(f"缺少环境变量 {name}；请复制 .env.example 为 .env 后填写")
    return value


def load_settings() -> Settings:
    load_dotenv()
    leader = ModelConfig(
        name="leader",
        base_url=_required("DEEPSEEK_BASE_URL").rstrip("/"),
        api_key=_required("DEEPSEEK_API_KEY"),
        model=_required("DEEPSEEK_MODEL"),
        tracking_id=os.getenv("DEEPSEEK_TRACKING_ID", "").strip(),
    )
    worker = ModelConfig(
        name="worker",
        base_url=_required("GLM_BASE_URL").rstrip("/"),
        api_key=_required("GLM_API_KEY"),
        model=_required("GLM_MODEL"),
        disable_thinking=os.getenv("GLM_DISABLE_THINKING", "1").strip() == "1",
    )
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    fallback = None
    if openai_key and not openai_key.startswith("请填入"):
        fallback = ModelConfig(
            name="openai_fallback",
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
            api_key=openai_key,
            model=os.getenv("OPENAI_MODEL", "gpt-5").strip(),
        )
    return Settings(
        leader=leader,
        fallback_leader=fallback,
        worker=worker,
        runtime_dir=Path(os.getenv("RUNTIME_DIR", ".runtime")),
        max_source_chars=int(os.getenv("MAX_SOURCE_CHARS", "20000")),
        max_download_bytes=int(os.getenv("MAX_DOWNLOAD_BYTES", "2000000")),
    )
