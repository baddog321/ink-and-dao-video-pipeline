#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render both language editions of one episode. Nothing is uploaded."""
import argparse
import json
from pathlib import Path

from build_episode import render, validate_storyboard


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("episode", help="Episode directory containing storyboard.json and en/storyboard.json")
    ap.add_argument("--skip-tts", action="store_true", help="Reuse existing narration")
    ap.add_argument("--cover-only", action="store_true", help="Generate covers and copy only, offline")
    ap.add_argument("--no-topics-update", action="store_true", help="Do not change topics.json")
    a = ap.parse_args()
    root = Path(a.episode).resolve()
    paths = [root / "storyboard.json", root / "en" / "storyboard.json"]
    # Validate both editions before starting the longer rendering work.
    for p in paths:
        validate_storyboard(json.loads(p.read_text(encoding="utf-8")), p.parent)
    for p in paths:
        label = root.name if p == paths[0] else root.name + "/en"
        print(f"=== {label} ===")
        render(p, a.skip_tts, a.no_topics_update, a.cover_only)


if __name__ == "__main__":
    main()
