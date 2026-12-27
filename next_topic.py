#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Print the first pending topic and the next episode number. Read-only."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def next_topic(root=ROOT):
    data = json.loads((root / "topics.json").read_text(encoding="utf-8"))
    topics = data["topics"]
    numbers = []
    for p in (root / "episodes").glob("ep*"):
        m = re.fullmatch(r"ep(\d+)", p.name)
        if p.is_dir() and m:
            numbers.append(int(m.group(1)))
    pending = [t for t in topics if t.get("status") == "pending"]
    return {
        "next_episode": f"ep{max(numbers, default=0) + 1:02d}",
        "pending_count": len(pending),
        "next_topic": pending[0] if pending else None,
        "used_ids": [t["id"] for t in topics if t.get("status") != "pending"],
    }


if __name__ == "__main__":
    print(json.dumps(next_topic(), ensure_ascii=False, indent=2))
