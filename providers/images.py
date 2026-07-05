from __future__ import annotations

from pathlib import Path
from textwrap import wrap

from PIL import Image, ImageDraw, ImageFont

from pipeline.config import Settings
from pipeline.errors import PipelineError


class ImageProvider:
    name = "base"

    def generate(self, prompt: str, output_path: Path, scene_id: str) -> None:
        raise NotImplementedError


class MockImageProvider(ImageProvider):
    name = "mock"

    def __init__(self, settings: Settings):
        self.settings = settings

    def generate(self, prompt: str, output_path: Path, scene_id: str) -> None:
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


def get_image_provider(settings: Settings) -> ImageProvider:
    provider = settings.image_provider.lower().strip()
    if provider == "mock":
        return MockImageProvider(settings)
    raise PipelineError(
        f"Unknown IMAGE_PROVIDER: {settings.image_provider}. "
        "This scaffold currently ships with IMAGE_PROVIDER=mock; add your image API in providers/images.py."
    )
