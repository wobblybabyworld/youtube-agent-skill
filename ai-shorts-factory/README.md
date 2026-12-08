# AI Shorts Factory — Unhinged Planet

Modular AI-powered YouTube Shorts production system for **Unhinged Planet** (@unhinged_planet).

Stage 1: Video ingestion, transcription and scene detection.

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
│   ├── channel.json        Channel identity and format settings
│   ├── editorial.json      Content rules and scoring weights
│   └── render.json         Render and caption settings
├── src/
│   ├── ingest.py           Video ingestion with rights tracking
│   ├── transcribe.py       faster-whisper transcription to SRT
│   ├── scenes.py           PySceneDetect scene boundaries
│   └── pipeline.py         Orchestrates all Stage 1 steps
├── tests/
│   └── test_stage1.py      Automated test suite
├── sources/                Ingested video files
├── transcripts/            SRT files and transcript metadata
├── metadata/               Registry, ffprobe data, scene data
├── candidates/             (Stage 2) Candidate clip JSONs
├── renders/                (Stage 2) Final rendered Shorts
├── clips/                  (Stage 2) Extracted clips
└── logs/
```

## Stage 1 commands

### Full pipeline (recommended)

```bash
# Process your own recording
python3 src/pipeline.py /path/to/recording.mp4

# Process your own livestream
python3 src/pipeline.py /path/to/stream.mp4 --rights own_livestream

# Process an authorised YouTube video
python3 src/pipeline.py "https://youtube.com/watch?v=XXXX" --rights authorized_download

# Use a larger model for better accuracy (slower)
python3 src/pipeline.py /path/to/video.mp4 --model small
```

### Individual components

```bash
# Ingest only
python3 src/ingest.py /path/to/video.mp4 --rights own_recording

# Transcribe only
python3 src/transcribe.py sources/video.mp4 --model base

# Scene detection only
python3 src/scenes.py sources/video.mp4
```

### Run tests

```bash
python3 tests/test_stage1.py
```

## Rights categories

Every ingested video is tagged with a rights classification:

| Category | Meaning |
|---|---|
| `own_recording` | Your own gameplay recording — full rights |
| `own_livestream` | Your own livestream recording — full rights |
| `authorized_download` | Downloaded with owner authorisation |
| `licensed` | Licensed footage — see license_details |
| `unknown` | Rights not verified — blocked from production |

URLs with `--rights unknown` are rejected. Editing, cropping or adding captions
does not make third-party footage copyright-safe.

## Model sizes

| Model | Size | Speed (CPU) | Quality | Use case |
|---|---|---|---|---|
| `tiny` | 75 MB | ~10x realtime | Low | Testing |
| `base` | 150 MB | ~5x realtime | Good | Default for gaming clips |
| `small` | 500 MB | ~2x realtime | Better | Livestreams with mixed audio |
| `medium` | 1.5 GB | ~0.7x realtime | High | Final production runs |
| `large-v3` | 3 GB | ~0.3x realtime | Highest | Critical content |

Speed estimates are for this environment (4-core CPU, no GPU).

## Limitations

- **No GPU**: Transcription runs on CPU only. A 1-hour livestream with the base
  model takes roughly 12 minutes.
- **No auto-publish**: Nothing uploads to YouTube. All output requires human review.
- **Network**: Model downloads need huggingface.co access.
- **Stage 1 only**: Candidate identification, scoring, rendering and caption
  styling are not yet implemented.

## What comes next

- Stage 2: Candidate moment identification and scoring
- Stage 3: 9:16 rendering with ASS captions
- Stage 4: Title, description and hashtag generation
- Stage 5: Batch processing for 3–5 Shorts per day
