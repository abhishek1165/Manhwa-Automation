# Manwha Automation Pipeline

Local, review-first pipeline for turning a chapter PDF, URL, or text file into structured production assets for a YouTube recap/review video.

The pipeline is built around editable checkpoints. Every stage writes JSON and CSV outputs so you can review, fix, and rerun without regenerating expensive assets.

## What it creates

```text
outputs/{project_slug}/chapter_001/
  source/
  extracted/
  analysis/
  script/
  scenes/
  audio/
  images/
  clips/
  final/
  metadata/
  reports/
```

## Setup

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Optional but recommended for final video work:

- Install FFmpeg and make sure `ffmpeg -version` works in PowerShell.
- Install Tesseract if you want OCR fallback for scanned PDFs.

## Quick test with the included sample

```powershell
python main.py all --input samples/sample_chapter.txt --chapter 1 --title "Sample Chapter"
```

This uses mock providers by default. It creates placeholder narration WAV files and placeholder PNG images, which lets you test the whole folder/JSON flow without API keys.

PDF extraction can be checked with:

```powershell
python main.py all --input samples/sample_chapter.pdf --chapter 2 --title "Sample PDF Chapter"
```

## Start the local dashboard

```powershell
python web_app.py --port 7860
```

Then open:

```text
http://127.0.0.1:7860
```

The dashboard lets you upload a chapter file, run the full pipeline, rerun individual stages, and open the generated JSON/CSV/script files.

## Typical commands

```powershell
python main.py ingest --input "chapter.pdf" --chapter 1 --title "Chapter Title"
python main.py extract --project "outputs/chapter-title/chapter_001"
python main.py notes --project "outputs/chapter-title/chapter_001"
python main.py script --project "outputs/chapter-title/chapter_001"
python main.py scenes --project "outputs/chapter-title/chapter_001"
python main.py narration --project "outputs/chapter-title/chapter_001"
python main.py images --project "outputs/chapter-title/chapter_001"
python main.py motion --project "outputs/chapter-title/chapter_001"
python main.py assemble --project "outputs/chapter-title/chapter_001"
python main.py metadata --project "outputs/chapter-title/chapter_001"
```

## Providers

Default providers are mocks:

```env
LLM_PROVIDER=mock
TTS_PROVIDER=mock
IMAGE_PROVIDER=mock
```

The project includes provider hooks for real services. Add API keys in `.env`, then switch the provider names.

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4.1-mini

TTS_PROVIDER=elevenlabs
ELEVENLABS_API_KEY=your_key_here
ELEVENLABS_VOICE_ID=your_voice_id_here
```

## Review workflow

Generated scene rows include:

```text
review_status = pending | approved | needs_edit | rejected
```

Edit `scenes/scenes.json` or `scenes/scenes.csv`, approve what you want, then rerun later stages. Expensive stages skip existing files unless you pass `--force`.

## Copyright note

Use this for transformative recap, review, commentary, and analysis. Do not reproduce long copyrighted dialogue or publish fully automated output without human review.
