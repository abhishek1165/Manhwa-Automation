from __future__ import annotations

import json
import re
from typing import Any

from pipeline.config import Settings
from pipeline.errors import PipelineError
from schemas import ChapterNotes, MajorEvent, PageExtract, Scene, ScriptSection, YouTubeMetadata, YouTubeScript
from schemas.models import CharacterNote


class LLMProvider:
    name = "base"

    def chapter_notes(self, pages: list[PageExtract], manifest: dict[str, Any]) -> ChapterNotes:
        raise NotImplementedError

    def script(self, notes: ChapterNotes) -> YouTubeScript:
        raise NotImplementedError

    def scenes(self, script: YouTubeScript, aspect_ratio: str) -> list[Scene]:
        raise NotImplementedError

    def metadata(self, notes: ChapterNotes, script: YouTubeScript) -> YouTubeMetadata:
        raise NotImplementedError


class MockLLMProvider(LLMProvider):
    name = "mock"

    def chapter_notes(self, pages: list[PageExtract], manifest: dict[str, Any]) -> ChapterNotes:
        text = "\n".join(page.text for page in pages)
        title = manifest.get("chapter_title", "Untitled Chapter")
        chapter = int(manifest.get("chapter_number", 1))
        sentences = _sentences(text)
        event_sentences = sentences[:5] or ["The chapter introduces the main conflict and sets up the next turn."]
        events = [
            MajorEvent(
                event_id=f"event_{idx:03d}",
                summary=sentence[:280],
                pages=[min(idx, max(len(pages), 1))],
                importance="high" if idx == 1 else "medium",
            )
            for idx, sentence in enumerate(event_sentences, start=1)
        ]
        short = event_sentences[0][:220] if event_sentences else "A short chapter summary is pending review."
        long = " ".join(event_sentences)[:1200]
        return ChapterNotes(
            chapter_title=title,
            chapter_number=chapter,
            source_page_count=len(pages),
            short_summary=short,
            long_summary=long or short,
            characters=[CharacterNote(name="Main character", role="lead", notes="Detected by mock provider; edit after review.")],
            locations=["Primary setting"],
            major_events=events,
            emotional_beats=["tension rises", "momentum shifts"],
            unresolved_questions=["What consequence will this chapter create next?"],
            continuity_notes=["Verify character names and page references manually."],
            content_warnings=[],
            page_ranges=[f"1-{max(len(pages), 1)}"],
        )

    def script(self, notes: ChapterNotes) -> YouTubeScript:
        sections: list[ScriptSection] = [
            ScriptSection(
                section_id="section_001",
                kind="hook",
                narration_text=(
                    f"{notes.chapter_title} wastes no time setting up a chapter built around pressure, "
                    "choice, and a clear shift in momentum."
                ),
                estimated_duration_sec=10,
                host_notes="Tighten this hook after reviewing the chapter tone.",
            ),
            ScriptSection(
                section_id="section_002",
                kind="context",
                narration_text=(
                    "Before getting into the biggest moments, remember that this should be framed as "
                    "commentary and recap rather than a replacement for reading the chapter."
                ),
                estimated_duration_sec=12,
            ),
        ]
        for idx, event in enumerate(notes.major_events, start=3):
            sections.append(
                ScriptSection(
                    section_id=f"section_{idx:03d}",
                    kind="recap",
                    narration_text=(
                        f"The key beat here is this: {event.summary} "
                        "What makes it work is how it changes the emotional direction of the scene."
                    ),
                    estimated_duration_sec=max(12, _estimate_duration(event.summary, 150) + 8),
                    source_event_ids=[event.event_id],
                )
            )
        sections.append(
            ScriptSection(
                section_id=f"section_{len(sections) + 1:03d}",
                kind="analysis",
                narration_text=(
                    "The most interesting part is not just what happens, but what the chapter is preparing. "
                    + " ".join(notes.unresolved_questions)
                ),
                estimated_duration_sec=16,
            )
        )
        sections.append(
            ScriptSection(
                section_id=f"section_{len(sections) + 1:03d}",
                kind="ending",
                narration_text=(
                    "That is the chapter recap. The next question is whether this setup pays off immediately "
                    "or turns into a longer conflict."
                ),
                estimated_duration_sec=10,
            )
        )
        narration = "\n\n".join(section.narration_text for section in sections)
        return YouTubeScript(
            chapter_title=notes.chapter_title,
            chapter_number=notes.chapter_number,
            target_duration_sec=sum(section.estimated_duration_sec for section in sections),
            sections=sections,
            narration_text=narration,
        )

    def scenes(self, script: YouTubeScript, aspect_ratio: str) -> list[Scene]:
        scenes: list[Scene] = []
        for idx, section in enumerate(script.sections, start=1):
            mood = "tense" if section.kind in {"hook", "recap"} else "reflective"
            scenes.append(
                Scene(
                    scene_id=f"scene_{idx:03d}",
                    script_section_id=section.section_id,
                    narration_text=section.narration_text,
                    estimated_duration_sec=section.estimated_duration_sec,
                    visual_description=f"Cinematic anime-style scene for the {section.kind} section.",
                    image_prompt=(
                        f"cinematic anime-style illustration, {mood} mood, dramatic lighting, "
                        f"chapter recap visual, no text, 16:9, scene based on: {section.narration_text[:220]}"
                    ),
                    motion_effect=["slow_zoom_in", "pan_right", "slow_zoom_out", "pan_left", "hold"][(idx - 1) % 5],
                    camera_movement="subtle editorial camera movement",
                    transition="crossfade",
                    mood=mood,
                    characters_visible=["main character"] if section.kind in {"hook", "recap"} else [],
                    location="story setting",
                    aspect_ratio=aspect_ratio,
                    output_image_path=f"images/scene_{idx:03d}.png",
                    output_audio_path=f"audio/scene_{idx:03d}.wav",
                    output_video_path=f"clips/scene_{idx:03d}.mp4",
                    review_status="pending",
                )
            )
        return scenes

    def metadata(self, notes: ChapterNotes, script: YouTubeScript) -> YouTubeMetadata:
        base = notes.chapter_title.strip() or f"Chapter {notes.chapter_number}"
        return YouTubeMetadata(
            title_options=[
                f"{base} Explained | Full Chapter Recap",
                f"{base} Review: The Big Turning Point",
                f"What Happened in {base}? Chapter Recap",
            ],
            description=(
                f"Review and recap of {base}. This video summarizes the major events, emotional beats, "
                "and setup for the next chapter with commentary and analysis.\n\n"
                "This is a transformative review/recap intended for discussion."
            ),
            hashtags=["#manga", "#manhwa", "#recap", "#review", "#anime"],
            thumbnail_prompts=[
                f"dramatic anime-style thumbnail for {base}, intense expression, high contrast, no text",
                f"cinematic chapter recap thumbnail, emotional turning point, bold composition, no text",
            ],
        )


class OpenAITextProvider(MockLLMProvider):
    name = "openai"

    def __init__(self, settings: Settings):
        if not settings.openai_api_key:
            raise PipelineError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        self.settings = settings

    def _json_chat(self, system: str, user: str) -> dict[str, Any]:
        try:
            from openai import OpenAI
        except Exception as exc:
            raise PipelineError("Install the openai package to use LLM_PROVIDER=openai.") from exc
        client = OpenAI(api_key=self.settings.openai_api_key)
        response = client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.4,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        return json.loads(content)

    def chapter_notes(self, pages: list[PageExtract], manifest: dict[str, Any]) -> ChapterNotes:
        text = "\n\n".join(f"Page {p.page_number}:\n{p.text[:3000]}" for p in pages)
        system = "Create concise, transformative chapter notes. Return valid JSON only."
        user = f"""
Return JSON matching this shape:
{{
  "chapter_title": "...",
  "chapter_number": 1,
  "source_page_count": 1,
  "short_summary": "...",
  "long_summary": "...",
  "characters": [{{"name": "...", "role": "...", "notes": "..."}}],
  "locations": ["..."],
  "major_events": [{{"event_id": "event_001", "summary": "...", "pages": [1], "characters": [], "importance": "medium"}}],
  "emotional_beats": ["..."],
  "unresolved_questions": ["..."],
  "continuity_notes": ["..."],
  "content_warnings": [],
  "page_ranges": ["1-3"]
}}

Do not copy long dialogue. Chapter title: {manifest.get("chapter_title")}. Chapter number: {manifest.get("chapter_number")}.

Extracted text:
{text[:18000]}
"""
        return ChapterNotes.model_validate(self._json_chat(system, user))

    def script(self, notes: ChapterNotes) -> YouTubeScript:
        system = "Write a natural YouTube voiceover script for transformative recap/commentary. Return JSON only."
        user = f"""
Return JSON matching this shape:
{{
  "chapter_title": "...",
  "chapter_number": 1,
  "target_duration_sec": 180,
  "sections": [
    {{"section_id": "section_001", "kind": "hook", "narration_text": "...", "estimated_duration_sec": 12, "source_event_ids": [], "host_notes": ""}}
  ],
  "narration_text": "..."
}}

Use these chapter notes:
{notes.model_dump_json(indent=2)}
"""
        return YouTubeScript.model_validate(self._json_chat(system, user))

    def scenes(self, script: YouTubeScript, aspect_ratio: str) -> list[Scene]:
        system = "Convert a video script into an image-generation shot list. Return JSON only."
        user = f"""
Return JSON with one key, "scenes", containing an array of scene objects matching this shape:
{{
  "scene_id": "scene_001",
  "script_section_id": "section_001",
  "narration_text": "...",
  "estimated_duration_sec": 8,
  "visual_description": "...",
  "image_prompt": "...",
  "negative_prompt": "text, watermark, logo, distorted face, extra limbs",
  "motion_effect": "slow_zoom_in",
  "camera_movement": "subtle push-in",
  "transition": "crossfade",
  "mood": "tense",
  "characters_visible": [],
  "location": "...",
  "aspect_ratio": "{aspect_ratio}",
  "output_image_path": "images/scene_001.png",
  "output_audio_path": "audio/scene_001.wav",
  "output_video_path": "clips/scene_001.mp4",
  "review_status": "pending"
}}

Script:
{script.model_dump_json(indent=2)}
"""
        data = self._json_chat(system, user)
        return [Scene.model_validate(item) for item in data.get("scenes", [])]

    def metadata(self, notes: ChapterNotes, script: YouTubeScript) -> YouTubeMetadata:
        system = "Create YouTube metadata for a transformative recap/review. Return JSON only."
        user = f"""
Return JSON with title_options, description, hashtags, and thumbnail_prompts.

Notes:
{notes.model_dump_json(indent=2)}

Script:
{script.model_dump_json(indent=2)}
"""
        return YouTubeMetadata.model_validate(self._json_chat(system, user))


def _sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [part.strip() for part in parts if len(part.strip()) > 20]


def _estimate_duration(text: str, wpm: int) -> int:
    words = len(text.split())
    return max(4, round(words / max(wpm, 1) * 60))


def get_llm_provider(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.lower().strip()
    if provider == "mock":
        return MockLLMProvider()
    if provider == "openai":
        return OpenAITextProvider(settings)
    raise PipelineError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
