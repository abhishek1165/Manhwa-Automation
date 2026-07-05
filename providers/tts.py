from __future__ import annotations

import math
import wave
from pathlib import Path

import requests

from pipeline.config import Settings
from pipeline.errors import PipelineError


class TTSProvider:
    name = "base"
    extension = ".wav"

    def synthesize(self, text: str, output_path: Path, estimated_duration_sec: int) -> float:
        raise NotImplementedError


class MockTTSProvider(TTSProvider):
    name = "mock"
    extension = ".wav"

    def synthesize(self, text: str, output_path: Path, estimated_duration_sec: int) -> float:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        duration = max(1.0, float(estimated_duration_sec))
        sample_rate = 22050
        frames = int(duration * sample_rate)
        with wave.open(str(output_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            chunk = b"\x00\x00" * sample_rate
            for _ in range(math.ceil(frames / sample_rate)):
                wav.writeframes(chunk)
        return duration


class ElevenLabsProvider(TTSProvider):
    name = "elevenlabs"
    extension = ".mp3"

    def __init__(self, settings: Settings):
        if not settings.elevenlabs_api_key:
            raise PipelineError("ELEVENLABS_API_KEY is required when TTS_PROVIDER=elevenlabs.")
        if not settings.elevenlabs_voice_id:
            raise PipelineError("ELEVENLABS_VOICE_ID is required when TTS_PROVIDER=elevenlabs.")
        self.settings = settings

    def synthesize(self, text: str, output_path: Path, estimated_duration_sec: int) -> float:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{self.settings.elevenlabs_voice_id}"
        response = requests.post(
            url,
            headers={
                "xi-api-key": self.settings.elevenlabs_api_key,
                "accept": "audio/mpeg",
                "content-type": "application/json",
            },
            json={
                "text": text,
                "model_id": self.settings.elevenlabs_model,
                "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
            },
            timeout=self.settings.request_timeout_sec,
        )
        if response.status_code >= 400:
            raise PipelineError(f"ElevenLabs request failed: {response.status_code} {response.text[:500]}")
        output_path.write_bytes(response.content)
        return float(estimated_duration_sec)


def get_tts_provider(settings: Settings) -> TTSProvider:
    provider = settings.tts_provider.lower().strip()
    if provider == "mock":
        return MockTTSProvider()
    if provider == "elevenlabs":
        return ElevenLabsProvider(settings)
    raise PipelineError(f"Unknown TTS_PROVIDER: {settings.tts_provider}")
