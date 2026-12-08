# AI Shorts Factory — Unhinged Planet

Modular AI-powered YouTube Shorts production system for **Unhinged Planet** (@unhinged_planet).

- **Stage 1**: Video ingestion, transcription and scene detection.
- **Stage 2**: AI content discovery — candidate detection, scoring, allocation and human review.
- **Stage 3**: 9:16 rendering — clip extraction, ASS captions and vertical Short encoding.
- **Original content ($0)**: scripted, fully original animated skits with synthesised music and
  sound effects. No third-party footage, no paid APIs. See *Original content workflow* below.

## Content strategy

- 70% relatable humour / 30% GTA entertainment
- Caption-led storytelling using licensed and authorised footage only
- The creator does not play games, record gameplay, appear on camera, or use personal voice
- All sources must be authorised, licensed or legally usable
- Editing, cropping or adding captions does not make third-party footage copyright-safe

## Requirements

- Python 3.10+
- FFmpeg
- yt-dlp
- faster-whisper
- PySceneDetect (with OpenCV)

Install dependencies:

```bash
pip3 install yt-dlp faster-whisper scenedetect[opencv]
```

faster-whisper downloads models from huggingface.co on first run. If running in a
restricted network environment, allow these hosts:

- `huggingface.co`
- `cdn-lfs.huggingface.co`
- `cdn-lfs-us-1.hf.co`
- `cas-server.xethub.hf.co`

## Folder structure

```
ai-shorts-factory/
├── config/
│   ├── channel.json        Channel identity, allocation and creator role
│   ├── editorial.json      Content rules and scoring weights
│   └── render.json         Render and caption settings
├── src/
│   ├── ingest.py           Video ingestion with rights tracking
│   ├── transcribe.py       faster-whisper transcription to SRT
│   ├── scenes.py           PySceneDetect scene boundaries
│   ├── detect.py           Candidate moment detection engine
│   ├── score.py            Five-dimension scoring engine (100-point scale)
│   ├── candidates.py       Candidate extraction and metadata
│   ├── allocate.py         70/30 content allocation engine
│   ├── review.py           Human review CLI
│   ├── clip.py             Clip extraction from source video
│   ├── captions.py         SRT-to-ASS caption generation
│   ├── render.py           9:16 crop, caption burn-in and encoding
│   ├── pipeline.py         Orchestrates Stage 1 + Stage 2 (never renders)
│   ├── skit.py             Original animated chat-skit renderer
│   ├── audio_synth.py      Original music + SFX synthesis
│   ├── make_short.py       Script -> finished Short with metadata
│   └── qc.py               Automated quality control for finished Shorts
├── scripts/                Original skit scripts (JSON)
├── tests/
│   ├── test_stage1.py      Stage 1 test suite (7 tests)
│   ├── test_stage2.py      Stage 2 test suite (19 tests)
│   ├── test_stage3.py      Stage 3 test suite (25 tests)
│   └── test_original.py    Original-content workflow tests (10 tests)
├── sources/                Ingested video files
├── transcripts/            SRT files and transcript metadata
├── metadata/               Registry, ffprobe data, scene data
├── candidates/             Candidate clip JSONs
├── renders/                Final rendered Shorts and ASS files
├── clips/                  Extracted source clips
└── logs/
```

## Original content workflow ($0, no third-party footage)

The channel makes its own footage. Each Short starts as a script in `scripts/*.json`
(timed chat messages, captions, metadata) and is produced locally on CPU:

```bash
python3 src/make_short.py scripts/3am_brain.json
# -> renders/3am_brain_short.mp4       1080x1920 H.264/AAC, captions, music + SFX
# -> renders/3am_brain_metadata.json   title, description, hashtags, status: pending_review
```

| Step | Module | What it does |
|---|---|---|
| Audio | `audio_synth.py` | Music and sound effects synthesised from scratch (numpy). No samples, nothing to license |
| Visuals | `skit.py` | Animated chat-skit drawn frame by frame in Pillow, piped to FFmpeg |
| Captions + encode | `captions.py`, `render.py` | Stage 3, unchanged |
| Output | `make_short.py` | Verifies the MP4 (1080x1920, h264/aac, not silent, 15-40s) and writes metadata |

Second script, `scripts/3am_brain_v2.json`, is the quality-controlled revision (frame-0 hook, held clock,
callback ending, softer audio, higher bitrate). Run automated QC on any finished Short (read-only):

```bash
python3 src/qc.py renders/3am_brain_v2_short.mp4 scripts/3am_brain_v2.json --json-out renders/3am_brain_v2_qc.json
```

QC checks format, duration, bitrate, loudness and true peak (<= -1 dBTP), SFX balance (measured on separate
music/SFX stems), dead air, frame-0 content, clock hold, caption spoilers, safe areas and an originality scan.
Whether it is actually funny or looks good still needs human eyes.

Nothing is published. Output is `pending_review` / `approved_by_human: false`; you watch it and
upload it yourself. The Stage 2/3 approval gate still applies to any discovered/third-party
candidates. Original scripts are your own work, so the human checkpoint is reviewing the
finished Short before upload.

`bpy` (Blender as a Python module, free) renders on CPU with the Cycles engine only; Eevee needs a
GPU/EGL. It is reserved for the GTA-inspired lane (original low-poly scenes, no Rockstar names,
logos, fonts or HUD).

## Full pipeline

```bash
# Stage 1 + Stage 2 — ingest, transcribe, find and score candidates (renders nothing)
python3 src/pipeline.py /path/to/video.mp4 --rights authorized_download

# Process licensed footage
python3 src/pipeline.py /path/to/licensed_clip.mp4 --rights licensed --rights-notes "License ref: ABC-123"

# Download and process an authorised YouTube video
python3 src/pipeline.py "https://youtube.com/watch?v=XXXX" --rights authorized_download

# Stage 1 only (ingest, transcribe, scenes — no candidate detection)
python3 src/pipeline.py /path/to/video.mp4 --skip-stage2

# Then: review and approve candidates, and only then render them
python3 src/review.py candidates/video_candidates.json
python3 src/render.py --candidates candidates/video_candidates.json

# Custom batch size
python3 src/pipeline.py /path/to/video.mp4 --batch-size 10

# Use a larger model for better accuracy (slower)
python3 src/pipeline.py /path/to/video.mp4 --model small
```

## Stage 2 commands

### Candidate detection (standalone)

```bash
# Detect and score candidates from an existing transcript
python3 src/candidates.py transcripts/video.meta.json \
    --source-entry metadata/video.json \
    --scenes metadata/video.scenes.json
```

### Human review

```bash
# Interactive review — approve, reject, or defer candidates
python3 src/review.py candidates/video_candidates.json

# List all candidates
python3 src/review.py candidates/video_candidates.json --list

# Filter by review status
python3 src/review.py candidates/video_candidates.json --list --status pending

# Show only approved candidates
python3 src/review.py candidates/video_candidates.json --approved-only
```

## Stage 3 commands

### Clip extraction

```bash
# Extract a clip from a source video
python3 src/clip.py sources/video.mp4 --start 15.0 --end 42.0

# Fast extraction using stream copy (keyframe-aligned)
python3 src/clip.py sources/video.mp4 --start 15.0 --end 42.0 --stream-copy
```

### Caption generation

```bash
# Generate ASS captions from an SRT file for a clip range
python3 src/captions.py transcripts/video.srt --output renders/clip.ass \
    --clip-start 15.0 --clip-end 42.0
```

### Rendering

```bash
# Render every human-approved candidate (clip + captions + 9:16) to renders/
python3 src/render.py --candidates candidates/video_candidates.json

# Low-level: render an already-extracted clip (no approval check; for testing)
python3 src/render.py clips/video_clip.mp4 --ass renders/clip.ass
```

### Individual Stage 1 components

```bash
# Ingest only
python3 src/ingest.py /path/to/video.mp4 --rights authorized_download

# Transcribe only
python3 src/transcribe.py sources/video.mp4 --model base

# Scene detection only
python3 src/scenes.py sources/video.mp4
```

## Run tests

```bash
# Stage 1 tests (requires ffmpeg, runs transcription)
python3 tests/test_stage1.py

# Stage 2 tests (no external dependencies — uses synthetic data)
python3 tests/test_stage2.py

# Stage 3 tests (requires ffmpeg — uses synthetic test videos)
python3 tests/test_stage3.py
```

## Scoring engine

Each candidate is scored on five dimensions (total 100 points):

| Dimension | Max | What it measures |
|---|---|---|
| Hook strength | 25 | Opening punch, speed, hook pattern |
| Entertainment | 25 | Comedy structure, reactions, signal density |
| Surprise & curiosity | 20 | Reactions, subverted expectations, physics |
| Relatability | 15 | Category breadth, global accessibility |
| Payoff | 15 | Ending strength, punchline delivery |

Priority levels:
- **High** (80+): Strong candidate — likely to perform well
- **Possible** (65-79): Worth reviewing — may need editing
- **Low** (<65): Weak — probably skip unless nothing else available

## Content allocation

Batch allocation targets 70% relatable humour / 30% GTA entertainment. The engine
never forces weak candidates into the allocation simply to meet a percentage. It
reports shortages so you know what to source next.

## Rights categories

Every ingested video is tagged with a rights classification:

| Category | Meaning |
|---|---|
| `own_recording` | Your own recording — full rights |
| `own_livestream` | Your own livestream recording — full rights |
| `authorized_download` | Downloaded with owner authorisation |
| `licensed` | Licensed footage — see license_details |
| `unknown` | Rights not verified — blocked from production |

URLs with `--rights unknown` are rejected. Never assume publicly available YouTube
footage is reusable.

## Model sizes

| Model | Size | Speed (CPU) | Quality | Use case |
|---|---|---|---|---|
| `tiny` | 75 MB | ~10x realtime | Low | Testing |
| `base` | 150 MB | ~5x realtime | Good | Default |
| `small` | 500 MB | ~2x realtime | Better | Mixed audio |
| `medium` | 1.5 GB | ~0.7x realtime | High | Production runs |
| `large-v3` | 3 GB | ~0.3x realtime | Highest | Critical content |

Speed estimates are for a 4-core CPU environment with no GPU.

## Detection capabilities

### Relatable humour signals (10 categories)
everyday_life, pov_comedy, workplace, student_school, friendship, relationship,
socially_awkward, money_struggles, expectations_vs_reality, unexpected_reactions

### GTA entertainment signals (7 categories)
npc_behaviour, physics_glitch, mission_fail, vehicle_chaos, wanted_level,
gta_vs_reality, streamer_reaction

### Comedy structure
Setup indicators, punchline indicators and reaction indicators are matched
independently and combined with content signals during scoring.

## Limitations

- **No GPU**: Transcription runs on CPU only
- **No visual understanding**: Detection is transcript-based only — no frame analysis,
  on-screen text recognition or facial expression detection. The module structure
  supports adding a vision model as another signal source.
- **No auto-publish**: Nothing uploads to YouTube. All output requires human review.
- **Network**: Model downloads need huggingface.co access.

## Rendering pipeline

Stage 3 takes approved candidates from Stage 2 and produces upload-ready
Shorts:

1. **Clip extraction** — FFmpeg cuts the source video at the candidate's
   timestamps with optional padding. Re-encodes by default for frame-accurate
   cuts; `--stream-copy` uses keyframe-aligned fast copy.

2. **ASS captions** — Transcript segments are filtered to the clip range,
   rebased to clip time, chunked into subtitle groups (default 6 words each)
   and styled from `config/render.json`. Supports line wrapping, bold, outline
   and shadow.

3. **9:16 rendering** — The clip is centre-cropped to 1080x1920 and ASS
   captions are burned in. Output uses H.264/AAC in MP4 at the quality
   settings in `config/render.json`.

**Approval gate:** nothing is ever rendered automatically. `pipeline.py` stops
after Stage 2. `render.py --candidates` re-reads the candidates file from disk
and renders only candidates with `review_status == "approved"`. In addition,
`clip.extract_candidate_clip` and `render.render_candidate` refuse any candidate
that is not approved or whose source rights are not verified, regardless of
caller.

Output: `renders/<candidate_id>_short.mp4` (1080x1920, H.264/AAC).

## What comes next

- Stage 4: Title, description and hashtag generation
- Stage 5: Batch processing for 3–5 Shorts per day
