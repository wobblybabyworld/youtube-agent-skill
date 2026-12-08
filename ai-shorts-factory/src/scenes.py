#!/usr/bin/env python3
"""Scene detection using PySceneDetect.

Finds scene boundaries and interesting visual transitions in source video.
"""

import argparse
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
METADATA_DIR = PROJECT_ROOT / "metadata"


def detect_scenes(video_path, threshold=27.0, min_scene_len_seconds=1.0):
    """Detect scene changes in a video. Returns list of (start, end) tuples in seconds."""
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import ContentDetector

    video = open_video(str(video_path))
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector(threshold=threshold, min_scene_len=round(min_scene_len_seconds * video.frame_rate)))

    print(f"Detecting scenes: {Path(video_path).name} (threshold={threshold})")
    scene_manager.detect_scenes(video, show_progress=False)
    scene_list = scene_manager.get_scene_list()

    scenes = []
    for scene in scene_list:
        start_sec = scene[0].get_seconds()
        end_sec = scene[1].get_seconds()
        scenes.append({
            "start": round(start_sec, 3),
            "end": round(end_sec, 3),
            "duration": round(end_sec - start_sec, 3),
        })

    print(f"  Found {len(scenes)} scenes")
    return scenes


def run(video_path, threshold=27.0, min_scene_len=1.0, output_name=None):
    """Detect scenes and save results."""
    video = Path(video_path).resolve()
    stem = output_name or video.stem

    scenes = detect_scenes(video, threshold=threshold, min_scene_len_seconds=min_scene_len)

    out_path = METADATA_DIR / f"{stem}.scenes.json"
    with open(out_path, "w") as f:
        json.dump({
            "source_file": str(video),
            "threshold": threshold,
            "min_scene_len_seconds": min_scene_len,
            "scene_count": len(scenes),
            "scenes": scenes,
        }, f, indent=2)

    print(f"  Saved: {out_path}")
    return scenes


def main():
    parser = argparse.ArgumentParser(description="Detect scene changes in a video")
    parser.add_argument("video", help="Path to video file")
    parser.add_argument("--threshold", type=float, default=27.0,
                        help="Content detection threshold (default: 27.0)")
    parser.add_argument("--min-scene-len", type=float, default=1.0,
                        help="Minimum scene length in seconds (default: 1.0)")
    parser.add_argument("--output-name", default=None)
    args = parser.parse_args()

    run(args.video, threshold=args.threshold, min_scene_len=args.min_scene_len,
        output_name=args.output_name)


if __name__ == "__main__":
    main()
