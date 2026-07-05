from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


def _bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def load_env_file(path: Path = Path(".env")) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class Settings(BaseModel):
    output_dir: Path = Path("outputs")
    aspect_ratio: str = "16:9"
    words_per_minute: int = 150
    force_regenerate: bool = False

    llm_provider: str = "mock"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    vision_model: str = "gpt-4o"
    vision_pages_per_batch: int = 20

    tts_provider: str = "mock"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_multilingual_v2"

    image_provider: str = "mock"
    image_width: int = 1280
    image_height: int = 720
    dalle_size: str = "1792x1024"
    dalle_quality: str = "standard"

    ffmpeg_path: str = "ffmpeg"
    use_ocr: bool = False
    tesseract_cmd: str = ""

    request_timeout_sec: int = Field(default=120, ge=1)


ENV_MAP = {
    "OUTPUT_DIR": "output_dir",
    "ASPECT_RATIO": "aspect_ratio",
    "WORDS_PER_MINUTE": "words_per_minute",
    "FORCE_REGENERATE": "force_regenerate",
    "LLM_PROVIDER": "llm_provider",
    "OPENAI_API_KEY": "openai_api_key",
    "OPENAI_MODEL": "openai_model",
    "VISION_MODEL": "vision_model",
    "VISION_PAGES_PER_BATCH": "vision_pages_per_batch",
    "TTS_PROVIDER": "tts_provider",
    "ELEVENLABS_API_KEY": "elevenlabs_api_key",
    "ELEVENLABS_VOICE_ID": "elevenlabs_voice_id",
    "ELEVENLABS_MODEL": "elevenlabs_model",
    "IMAGE_PROVIDER": "image_provider",
    "IMAGE_WIDTH": "image_width",
    "IMAGE_HEIGHT": "image_height",
    "DALLE_SIZE": "dalle_size",
    "DALLE_QUALITY": "dalle_quality",
    "FFMPEG_PATH": "ffmpeg_path",
    "USE_OCR": "use_ocr",
    "TESSERACT_CMD": "tesseract_cmd",
}


def load_settings(config_path: str | None = None) -> Settings:
    data: dict[str, Any] = {}
    if config_path:
        path = Path(config_path)
        if path.exists():
            data.update(json.loads(path.read_text(encoding="utf-8")))

    env_values = load_env_file()
    env_values.update(os.environ)
    for env_key, field_name in ENV_MAP.items():
        if env_key in env_values and env_values[env_key] != "":
            value: Any = env_values[env_key]
            if field_name in {"words_per_minute", "image_width", "image_height", "vision_pages_per_batch"}:
                value = int(value)
            if field_name in {"force_regenerate", "use_ocr"}:
                value = _bool(value)
            data[field_name] = value

    return Settings(**data)
