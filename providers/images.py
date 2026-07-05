from __future__ import annotations

from pathlib import Path
from textwrap import wrap

import requests

from pipeline.config import Settings
from pipeline.errors import PipelineError


class ImageProvider:
    name = "base"

    def generate(self, prompt: str, output_path: Path, scene_id: str) -> None:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Mock provider — dark placeholder card, no API key required
# ---------------------------------------------------------------------------

class MockImageProvider(ImageProvider):
    name = "mock"

    def __init__(self, settings: Settings):
        self.settings = settings

    def generate(self, prompt: str, output_path: Path, scene_id: str) -> None:
        try:
            from PIL import Image, ImageDraw, ImageFont
        except Exception as exc:
            raise PipelineError("Install Pillow to use the mock image provider: pip install Pillow") from exc

        output_path.parent.mkdir(parents=True, exist_ok=True)
        width = self.settings.image_width
        height = self.settings.image_height
        image = Image.new("RGB", (width, height), (22, 24, 29))
        draw = ImageDraw.Draw(image)
        try:
            title_font = ImageFont.truetype("arial.ttf", 48)
            body_font = ImageFont.truetype("arial.ttf", 28)
        except Exception:
            title_font = ImageFont.load_default()
            body_font = ImageFont.load_default()

        accent = (232, 84, 64)
        draw.rectangle([0, 0, width, 18], fill=accent)
        draw.rectangle([0, height - 18, width, height], fill=(75, 150, 130))
        draw.text((56, 60), scene_id.upper(), fill=(255, 255, 255), font=title_font)

        y = 150
        for line in wrap(prompt, width=72)[:10]:
            draw.text((56, y), line, fill=(222, 226, 232), font=body_font)
            y += 38
        draw.text((56, height - 78), "MOCK IMAGE - replace after review", fill=(180, 185, 192), font=body_font)
        image.save(output_path)


# ---------------------------------------------------------------------------
# DALL-E 3 provider — requires OPENAI_API_KEY + openai package
# ---------------------------------------------------------------------------

class DallE3Provider(ImageProvider):
    """Generates scene images via OpenAI DALL-E 3.

    Required .env entries:
        IMAGE_PROVIDER=dalle3
        OPENAI_API_KEY=sk-...

    Optional .env entries:
        DALLE_SIZE=1792x1024   (or 1024x1024 / 1024x1792)
        DALLE_QUALITY=standard  (or hd)
    """

    name = "dalle3"

    VALID_SIZES = {"1024x1024", "1024x1792", "1792x1024"}
    VALID_QUALITIES = {"standard", "hd"}

    def __init__(self, settings: Settings):
        if not settings.openai_api_key:
            raise PipelineError("OPENAI_API_KEY is required when IMAGE_PROVIDER=dalle3.")
        if settings.dalle_size not in self.VALID_SIZES:
            raise PipelineError(
                f"DALLE_SIZE '{settings.dalle_size}' is not valid. "
                f"Choose one of: {', '.join(sorted(self.VALID_SIZES))}"
            )
        if settings.dalle_quality not in self.VALID_QUALITIES:
            raise PipelineError(
                f"DALLE_QUALITY '{settings.dalle_quality}' is not valid. "
                f"Choose one of: {', '.join(sorted(self.VALID_QUALITIES))}"
            )
        self.settings = settings

    def generate(self, prompt: str, output_path: Path, scene_id: str) -> None:
        try:
            from openai import OpenAI
        except Exception as exc:
            raise PipelineError(
                "Install the openai package to use IMAGE_PROVIDER=dalle3: pip install openai"
            ) from exc

        output_path.parent.mkdir(parents=True, exist_ok=True)
        client = OpenAI(api_key=self.settings.openai_api_key)

        # DALL-E 3 has a 4000-character prompt limit
        safe_prompt = prompt[:4000]

        try:
            response = client.images.generate(
                model="dall-e-3",
                prompt=safe_prompt,
                size=self.settings.dalle_size,  # type: ignore[arg-type]
                quality=self.settings.dalle_quality,  # type: ignore[arg-type]
                n=1,
            )
        except Exception as exc:
            raise PipelineError(f"DALL-E 3 image generation failed for {scene_id}: {exc}") from exc

        image_url = response.data[0].url
        if not image_url:
            raise PipelineError(f"DALL-E 3 returned no image URL for {scene_id}.")

        img_response = requests.get(image_url, timeout=self.settings.request_timeout_sec)
        if img_response.status_code >= 400:
            raise PipelineError(
                f"Failed to download DALL-E 3 image for {scene_id}: "
                f"HTTP {img_response.status_code}"
            )

        output_path.write_bytes(img_response.content)


# ---------------------------------------------------------------------------
# Provider factory
# ---------------------------------------------------------------------------

def get_image_provider(settings: Settings) -> ImageProvider:
    provider = settings.image_provider.lower().strip()
    if provider == "mock":
        return MockImageProvider(settings)
    if provider == "dalle3":
        return DallE3Provider(settings)
    raise PipelineError(
        f"Unknown IMAGE_PROVIDER: '{settings.image_provider}'. "
        "Valid options are: mock, dalle3"
    )
