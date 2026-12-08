# AI Shorts Factory — Unhinged Planet

Modular AI-powered YouTube Shorts production system for **Unhinged Planet** (@unhinged_planet).

- **Stage 1**: Video ingestion, transcription and scene detection.
- **Stage 2**: AI content discovery — candidate detection, scoring, allocation and human review.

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
│   └── pipeline.py         Orchestrates Stage 1 + Stage 2
├── tests/
│   ├── test_stage1.py      Stage 1 test suite (7 tests)
│   └── test_stage2.py      Stage 2 test suite (19 tests)
├── sources/                Ingested video files
├── transcripts/            SRT files and transcript metadata
├── metadata/               Registry, ffprobe data, scene data
├── candidates/             Candidate clip JSONs
├── renders/                (Stage 3) Final rendered Shorts
├── clips/                  (Stage 3) Extracted clips
└── logs/
```

## Full pipeline

```bash
# Process an authorised video — runs Stage 1 + Stage 2
python3 src/pipeline.py /path/to/video.mp4 --rights authorized_download

# Process licensed footage
python3 src/pipeline.py /path/to/licensed_clip.mp4 --rights licensed --rights-notes "License ref: ABC-123"

# Download and process an authorised YouTube video
python3 src/pipeline.py "https://youtube.com/watch?v=XXXX" --rights authorized_download

# Stage 1 only (ingest, transcribe, scenes — no candidate detection)
python3 src/pipeline.py /path/to/video.mp4 --skip-stage2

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

## What comes next

- Stage 3: 9:16 rendering with ASS captions
- Stage 4: Title, description and hashtag generation
- Stage 5: Batch processing for 3–5 Shorts per day
