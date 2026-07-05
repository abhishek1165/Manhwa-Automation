from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


ReviewStatus = Literal["pending", "approved", "needs_edit", "rejected"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceInfo(StrictModel):
    source_type: Literal["pdf", "url", "text"]
    input: str
    local_path: str | None = None
    url: str | None = None


class PageExtract(StrictModel):
    page_number: int
    text: str
    text_length: int
    extraction_method: str
    ocr_attempted: bool = False
    image_path: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ExtractionReport(StrictModel):
    source_type: str
    page_count: int
    total_text_length: int
    pages_with_text: int
    pages_without_text: int
    ocr_enabled: bool
    warnings: list[str] = Field(default_factory=list)


class CharacterNote(StrictModel):
    name: str
    role: str = ""
    notes: str = ""


class MajorEvent(StrictModel):
    event_id: str
    summary: str
    pages: list[int] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)
    importance: Literal["low", "medium", "high"] = "medium"


class ChapterNotes(StrictModel):
    chapter_title: str
    chapter_number: int
    source_page_count: int
    short_summary: str
    long_summary: str
    characters: list[CharacterNote] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    major_events: list[MajorEvent] = Field(default_factory=list)
    emotional_beats: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    continuity_notes: list[str] = Field(default_factory=list)
    content_warnings: list[str] = Field(default_factory=list)
    page_ranges: list[str] = Field(default_factory=list)


class ScriptSection(StrictModel):
    section_id: str
    kind: Literal["hook", "context", "recap", "analysis", "ending"]
    narration_text: str
    estimated_duration_sec: int
    source_event_ids: list[str] = Field(default_factory=list)
    host_notes: str = ""


class YouTubeScript(StrictModel):
    chapter_title: str
    chapter_number: int
    target_duration_sec: int
    sections: list[ScriptSection]
    narration_text: str


class Scene(StrictModel):
    scene_id: str
    script_section_id: str
    narration_text: str
    estimated_duration_sec: int
    visual_description: str
    image_prompt: str
    negative_prompt: str = "text, watermark, logo, distorted face, extra limbs"
    motion_effect: Literal["slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right", "hold"] = "slow_zoom_in"
    camera_movement: str = "subtle push-in"
    transition: Literal["cut", "crossfade", "fade"] = "crossfade"
    mood: str = "dramatic"
    characters_visible: list[str] = Field(default_factory=list)
    location: str = ""
    aspect_ratio: str = "16:9"
    output_image_path: str = ""
    output_audio_path: str = ""
    output_video_path: str = ""
    review_status: ReviewStatus = "pending"


class VoiceoverItem(StrictModel):
    scene_id: str
    text: str
    audio_path: str
    provider: str
    duration_sec: float
    review_status: ReviewStatus = "pending"


class VoiceoverManifest(StrictModel):
    provider: str
    item_count: int
    items: list[VoiceoverItem]


class ImageItem(StrictModel):
    scene_id: str
    image_path: str
    provider: str
    prompt: str
    review_status: ReviewStatus = "pending"


class ImageManifest(StrictModel):
    provider: str
    item_count: int
    items: list[ImageItem]


class ClipItem(StrictModel):
    scene_id: str
    clip_path: str
    image_path: str
    audio_path: str
    duration_sec: float
    motion_effect: str


class ClipManifest(StrictModel):
    item_count: int
    items: list[ClipItem]


class YouTubeMetadata(StrictModel):
    title_options: list[str]
    description: str
    hashtags: list[str]
    thumbnail_prompts: list[str]
