#!/usr/bin/env python3
"""Video ingestion with rights tracking and duplicate prevention."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = PROJECT_ROOT / "sources"
METADATA_DIR = PROJECT_ROOT / "metadata"
REGISTRY_PATH = METADATA_DIR / "registry.json"

SOURCES_DIR.mkdir(exist_ok=True)
METADATA_DIR.mkdir(exist_ok=True)

RIGHTS_CATEGORIES = {
    "own_recording": "My own recording — full rights",
    "own_livestream": "My own livestream recording — full rights",
    "authorized_download": "Downloaded with owner authorization",
    "licensed": "Licensed footage — see license_details",
    "unknown": "Rights not verified — do not use in production",
}


def load_registry():
    if REGISTRY_PATH.exists():
        with open(REGISTRY_PATH) as f:
            return json.load(f)
    return {"videos": {}}


def save_registry(registry):
    with open(REGISTRY_PATH, "w") as f:
        json.dump(registry, f, indent=2)


def file_hash(path, chunk_size=65536):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def probe_metadata(path):
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Warning: ffprobe failed: {result.stderr.strip()}", file=sys.stderr)
        return {}
    return json.loads(result.stdout)


def extract_video_info(probe_data):
    info = {}
    fmt = probe_data.get("format", {})
    info["duration_seconds"] = float(fmt.get("duration", 0))
    info["file_size_bytes"] = int(fmt.get("size", 0))
    info["format_name"] = fmt.get("format_name", "unknown")

    for stream in probe_data.get("streams", []):
        if stream.get("codec_type") == "video":
            info["width"] = stream.get("width")
            info["height"] = stream.get("height")
            info["video_codec"] = stream.get("codec_name")
            info["fps"] = stream.get("r_frame_rate")
            break

    for stream in probe_data.get("streams", []):
        if stream.get("codec_type") == "audio":
            info["audio_codec"] = stream.get("codec_name")
            info["sample_rate"] = stream.get("sample_rate")
            break

    return info


def ingest_local(filepath, rights="own_recording", rights_notes=""):
    """Ingest a local video file with rights classification."""
    src = Path(filepath).resolve()
    if not src.exists():
        print(f"Error: File not found: {src}", file=sys.stderr)
        return None

    registry = load_registry()
    sha = file_hash(src)

    if sha in registry["videos"]:
        existing = registry["videos"][sha]
        print(f"Duplicate: already ingested as '{existing['filename']}' on {existing['ingested_at']}")
        return existing

    dest = SOURCES_DIR / src.name
    if dest.exists():
        dest = SOURCES_DIR / f"{src.stem}_{sha[:8]}{src.suffix}"

    shutil.copy2(src, dest)
    probe = probe_metadata(dest)
    video_info = extract_video_info(probe)

    entry = {
        "filename": dest.name,
        "source_type": "local",
        "original_path": str(src),
        "sha256": sha,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "rights": {
            "category": rights,
            "description": RIGHTS_CATEGORIES.get(rights, "Unknown"),
            "notes": rights_notes,
            "verified": rights != "unknown",
        },
        **video_info,
    }

    registry["videos"][sha] = entry
    save_registry(registry)

    meta_path = METADATA_DIR / f"{dest.stem}.json"
    with open(meta_path, "w") as f:
        json.dump({"source": entry, "ffprobe": probe}, f, indent=2)

    print(f"Ingested: {dest.name}")
    print(f"  Duration:  {video_info.get('duration_seconds', 0):.1f}s")
    print(f"  Resolution: {video_info.get('width', '?')}x{video_info.get('height', '?')}")
    print(f"  Rights:    {RIGHTS_CATEGORIES.get(rights, rights)}")
    print(f"  SHA256:    {sha[:16]}...")
    return entry


def ingest_url(url, rights="authorized_download", rights_notes=""):
    """Download a YouTube video with rights tracking."""
    if rights == "unknown":
        print("Error: Cannot ingest a URL with unknown rights. Specify --rights.", file=sys.stderr)
        return None

    registry = load_registry()
    for entry in registry["videos"].values():
        if entry.get("source_url") == url:
            print(f"Duplicate: already ingested as '{entry['filename']}' from this URL")
            return entry

    print(f"Downloading: {url}")
    output_template = str(SOURCES_DIR / "%(title)s.%(ext)s")
    cmd = [
        "yt-dlp", "--no-playlist",
        "--format", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format", "mp4",
        "--output", output_template,
        "--print", "after_move:filepath",
        "--no-overwrites",
        url,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Error: yt-dlp failed:\n{result.stderr.strip()}", file=sys.stderr)
        return None

    downloaded_path = result.stdout.strip().split("\n")[-1]
    if not downloaded_path or not Path(downloaded_path).exists():
        print("Error: Could not locate downloaded file", file=sys.stderr)
        return None

    dest = Path(downloaded_path)
    sha = file_hash(dest)

    if sha in registry["videos"]:
        existing = registry["videos"][sha]
        print(f"Duplicate: content matches '{existing['filename']}'")
        return existing

    probe = probe_metadata(dest)
    video_info = extract_video_info(probe)

    yt_meta_cmd = [
        "yt-dlp", "--no-download", "--print",
        '{"title":"%(title)s","uploader":"%(uploader)s","upload_date":"%(upload_date)s","duration":"%(duration)s"}',
        url,
    ]
    yt_result = subprocess.run(yt_meta_cmd, capture_output=True, text=True)
    yt_meta = {}
    if yt_result.returncode == 0:
        try:
            yt_meta = json.loads(yt_result.stdout.strip().split("\n")[-1])
        except json.JSONDecodeError:
            pass

    entry = {
        "filename": dest.name,
        "source_type": "youtube",
        "source_url": url,
        "sha256": sha,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "youtube_metadata": yt_meta,
        "rights": {
            "category": rights,
            "description": RIGHTS_CATEGORIES.get(rights, "Unknown"),
            "notes": rights_notes,
            "verified": rights != "unknown",
        },
        **video_info,
    }

    registry["videos"][sha] = entry
    save_registry(registry)

    meta_path = METADATA_DIR / f"{dest.stem}.json"
    with open(meta_path, "w") as f:
        json.dump({"source": entry, "ffprobe": probe}, f, indent=2)

    print(f"Ingested: {dest.name}")
    print(f"  Duration:  {video_info.get('duration_seconds', 0):.1f}s")
    print(f"  Resolution: {video_info.get('width', '?')}x{video_info.get('height', '?')}")
    print(f"  Rights:    {RIGHTS_CATEGORIES.get(rights, rights)}")
    print(f"  SHA256:    {sha[:16]}...")
    return entry


def main():
    parser = argparse.ArgumentParser(description="Ingest video — local file or YouTube URL")
    parser.add_argument("source", help="Local file path or YouTube URL")
    parser.add_argument("--rights", default="own_recording",
                        choices=list(RIGHTS_CATEGORIES.keys()),
                        help="Rights category (default: own_recording)")
    parser.add_argument("--rights-notes", default="", help="Additional rights details")
    args = parser.parse_args()

    source = args.source
    if source.startswith(("http://", "https://", "www.")):
        ingest_url(source, rights=args.rights, rights_notes=args.rights_notes)
    elif Path(source).exists():
        ingest_local(source, rights=args.rights, rights_notes=args.rights_notes)
    else:
        print(f"Error: '{source}' is not a valid file path or URL", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
