from __future__ import annotations

import base64
import json
import re
from pathlib import Path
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


# ---------------------------------------------------------------------------
# Mock provider — generates template output, no API needed
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# OpenAI provider — text + GPT-4o Vision for image-only manhwa PDFs
# ---------------------------------------------------------------------------

class OpenAITextProvider(MockLLMProvider):
    name = "openai"

    def __init__(self, settings: Settings):
        if not settings.openai_api_key:
            raise PipelineError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        self.settings = settings

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_client(self) -> Any:
        try:
            from openai import OpenAI
        except Exception as exc:
            raise PipelineError("Install the openai package to use LLM_PROVIDER=openai.") from exc
        return OpenAI(api_key=self.settings.openai_api_key)

    def _json_chat(self, system: str, user: str, model: str | None = None) -> dict[str, Any]:
        """Send a text-only chat and return parsed JSON."""
        client = self._get_client()
        response = client.chat.completions.create(
            model=model or self.settings.openai_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.4,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        return json.loads(content)

    def _vision_json_chat(self, system: str, content: list[dict[str, Any]]) -> dict[str, Any]:
        """Send a multimodal (vision) chat and return parsed JSON."""
        client = self._get_client()
        response = client.chat.completions.create(
            model=self.settings.vision_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )
        content_str = response.choices[0].message.content or "{}"
        return json.loads(content_str)

    def _vision_text_chat(self, system: str, content: list[dict[str, Any]]) -> str:
        """Send a multimodal (vision) chat and return plain text."""
        client = self._get_client()
        response = client.chat.completions.create(
            model=self.settings.vision_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            temperature=0.2,
            max_tokens=4096,
        )
        return response.choices[0].message.content or ""

    @staticmethod
    def _page_to_content_part(page: PageExtract, project_root: Path) -> dict[str, Any] | None:
        """Convert a PageExtract with an image_path into an OpenAI image_url content part."""
        if not page.image_path:
            return None
        img_path = project_root / page.image_path
        if not img_path.exists():
            return None
        img_bytes = img_path.read_bytes()
        b64 = base64.b64encode(img_bytes).decode()
        ext = img_path.suffix.lower().lstrip(".")
        mime = "image/png" if ext == "png" else "image/jpeg"
        return {
            "type": "image_url",
            "image_url": {
                "url": f"data:{mime};base64,{b64}",
                "detail": "low",  # sufficient for reading dialogue; cheaper than "high"
            },
        }

    # ------------------------------------------------------------------
    # Vision extraction — reads image-only pages in batches
    # ------------------------------------------------------------------

    def _vision_extract_pages(self, pages: list[PageExtract], manifest: dict[str, Any]) -> str:
        """Use GPT-4o Vision to read manhwa pages and return a rich text transcript.

        Processes pages in configurable batches to stay within context limits.
        Returns a combined text describing all dialogue, actions, and scenes.
        """
        project_root = Path(manifest.get("project_path", "."))
        title = manifest.get("chapter_title", "Untitled")
        chapter_num = manifest.get("chapter_number", 1)

        image_pages = [p for p in pages if p.image_path]
        if not image_pages:
            return ""

        batch_size = max(1, self.settings.vision_pages_per_batch)
        all_descriptions: list[str] = []

        system = (
            "You are a manhwa/webtoon content analyst. "
            "Your job is to extract the complete story content from manhwa panels accurately. "
            "Read all speech bubbles, thought bubbles, narration boxes, and sound effects. "
            "Describe character actions, emotions, and scene transitions faithfully."
        )

        total_batches = (len(image_pages) + batch_size - 1) // batch_size
        for batch_idx in range(total_batches):
            start = batch_idx * batch_size
            batch = image_pages[start: start + batch_size]
            page_range = f"{batch[0].page_number}–{batch[-1].page_number}"

            content: list[dict[str, Any]] = [
                {
                    "type": "text",
                    "text": (
                        f"These are pages {page_range} of '{title}' (Chapter {chapter_num}), "
                        f"a manhwa/webtoon (batch {batch_idx + 1}/{total_batches}). "
                        "For EACH page:\n"
                        "1. Quote ALL dialogue and speech bubble text verbatim\n"
                        "2. Describe character actions and reactions\n"
                        "3. Note scene changes, setting, and mood\n"
                        "4. Note any important sound effects (SFX)\n"
                        "Format: 'Page N: [content]'. Be thorough and accurate."
                    ),
                }
            ]

            for page in batch:
                part = self._page_to_content_part(page, project_root)
                if part:
                    content.append(part)

            if len(content) == 1:
                # No valid images in this batch — skip
                continue

            batch_text = self._vision_text_chat(system, content)
            all_descriptions.append(f"[Pages {page_range}]\n{batch_text}")

        return "\n\n".join(all_descriptions)

    # ------------------------------------------------------------------
    # Public pipeline methods
    # ------------------------------------------------------------------

    def chapter_notes(self, pages: list[PageExtract], manifest: dict[str, Any]) -> ChapterNotes:
        title = manifest.get("chapter_title", "Untitled Chapter")
        chapter_num = int(manifest.get("chapter_number", 1))
        page_count = len(pages)

        # Detect if this is an image-only chapter (e.g. manhwa PDF)
        has_text = any(p.text.strip() for p in pages)
        has_images = any(p.image_path for p in pages)
        use_vision = (not has_text) and has_images

        if use_vision:
            print(f"  [vision] Image-only PDF detected — using GPT-4o Vision to read {page_count} pages...")
            extracted_text = self._vision_extract_pages(pages, manifest)
            if not extracted_text:
                raise PipelineError(
                    "Vision extraction returned no content. "
                    "Check that page images exist in extracted/pages/ and OPENAI_API_KEY is valid."
                )
        else:
            extracted_text = "\n\n".join(
                f"Page {p.page_number}:\n{p.text[:3000]}" for p in pages
            )

        system = (
            "You are creating notes for a transformative YouTube recap/commentary video about a manhwa chapter. "
            "Summarize the story — do NOT reproduce long dialogue verbatim. Return valid JSON only."
        )
        user = f"""
Return JSON matching this shape exactly:
{{
  "chapter_title": "...",
  "chapter_number": {chapter_num},
  "source_page_count": {page_count},
  "short_summary": "2-3 sentence hook summary of the chapter's key event",
  "long_summary": "Full paragraph summary covering the whole chapter's events",
  "characters": [{{"name": "...", "role": "protagonist|antagonist|supporting", "notes": "brief character note"}}],
  "locations": ["..."],
  "major_events": [
    {{
      "event_id": "event_001",
      "summary": "One sentence description of the event",
      "pages": [1, 2],
      "characters": ["CharacterName"],
      "importance": "high|medium|low"
    }}
  ],
  "emotional_beats": ["e.g. shock", "tension", "relief"],
  "unresolved_questions": ["e.g. What will X do next?"],
  "continuity_notes": ["e.g. This connects to event Y from before"],
  "content_warnings": [],
  "page_ranges": ["1-{page_count}"]
}}

Chapter title: {title}. Chapter number: {chapter_num}.

Chapter content:
{extracted_text[:22000]}
"""
        return ChapterNotes.model_validate(
            self._json_chat(system, user, model=self.settings.openai_model)
        )

    def script(self, notes: ChapterNotes) -> YouTubeScript:
        system = (
            "You are an experienced YouTube scriptwriter specialising in manhwa/manga recap commentary. "
            "Write an engaging, natural-sounding voiceover script for a recap/review video. "
            "The style should feel like a passionate fan explaining to another fan — not a book report. "
            "Return JSON only."
        )
        user = f"""
Return JSON matching this shape:
{{
  "chapter_title": "...",
  "chapter_number": {notes.chapter_number},
  "target_duration_sec": 180,
  "sections": [
    {{
      "section_id": "section_001",
      "kind": "hook",
      "narration_text": "Engaging opening line that hooks the viewer immediately.",
      "estimated_duration_sec": 12,
      "source_event_ids": [],
      "host_notes": ""
    }}
  ],
  "narration_text": "Full concatenated narration text of all sections"
}}

Section kinds: hook, context, recap, analysis, ending.
- hook: 10-15 sec dramatic opener
- context: 10-15 sec brief "where we left off"
- recap: 20-40 sec per major event (use multiple recap sections)
- analysis: 15-25 sec commentary / deeper meaning
- ending: 10-15 sec call to action / tease what's next

Use these chapter notes:
{notes.model_dump_json(indent=2)}
"""
        return YouTubeScript.model_validate(self._json_chat(system, user))

    def scenes(self, script: YouTubeScript, aspect_ratio: str) -> list[Scene]:
        system = (
            "Convert a manhwa YouTube recap script into an image-generation shot list. "
            "Each scene needs a vivid, detailed image prompt that captures the emotional tone. "
            "Return JSON only."
        )
        user = f"""
Return JSON with one key "scenes" containing an array of scene objects:
{{
  "scenes": [
    {{
      "scene_id": "scene_001",
      "script_section_id": "section_001",
      "narration_text": "...",
      "estimated_duration_sec": 8,
      "visual_description": "What the viewer should be seeing on screen",
      "image_prompt": "Detailed AI image generation prompt — cinematic, specific, evocative. Include style, lighting, mood, character description, setting.",
      "negative_prompt": "text, watermark, logo, distorted face, extra limbs, blurry",
      "motion_effect": "slow_zoom_in",
      "camera_movement": "subtle push-in",
      "transition": "crossfade",
      "mood": "tense",
      "characters_visible": ["CharacterName"],
      "location": "scene location",
      "aspect_ratio": "{aspect_ratio}",
      "output_image_path": "images/scene_001.png",
      "output_audio_path": "audio/scene_001.wav",
      "output_video_path": "clips/scene_001.mp4",
      "review_status": "pending"
    }}
  ]
}}

motion_effect options: slow_zoom_in | slow_zoom_out | pan_left | pan_right | hold

Script to adapt:
{script.model_dump_json(indent=2)}
"""
        data = self._json_chat(system, user)
        return [Scene.model_validate(item) for item in data.get("scenes", [])]

    def metadata(self, notes: ChapterNotes, script: YouTubeScript) -> YouTubeMetadata:
        system = (
            "Create YouTube metadata for a transformative manhwa recap/review channel. "
            "Titles should be click-worthy but not clickbait. Return JSON only."
        )
        user = f"""
Return JSON with these keys:
{{
  "title_options": ["3 different YouTube title options — each under 70 characters"],
  "description": "YouTube description: 3-4 sentences summarising the video, then line break, then 'This is a transformative review/recap for discussion purposes.'",
  "hashtags": ["#manhwa", "#recap", "#relevant_tags", "10-15 total"],
  "thumbnail_prompts": ["2 DALL-E thumbnail prompt options — dramatic, no text in image, high contrast"]
}}

Notes:
{notes.model_dump_json(indent=2)}

Script:
{script.model_dump_json(indent=2)}
"""
        return YouTubeMetadata.model_validate(self._json_chat(system, user))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
