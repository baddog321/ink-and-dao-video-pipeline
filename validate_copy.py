#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check publishing copy against the project's platform rules. Never publishes."""
import argparse
import json
import re
import sys
from pathlib import Path

# Project publishing rules recorded on 2026-12-27. Platforms may change their limits.
RULES = {
    "douyin": {"title_max": 30, "hashtags_max": 5},
    "xiaohongshu": {"title_max": 20},
    "shipinhao": {"short_title_max": 16},
    "kuaishou": {"hashtags_max": 4},
}


def hashtags(text):
    return re.findall(r"#[^\s#]+", text or "")


def validate_copy(copy):
    issues = []
    for platform, rules in RULES.items():
        p = copy.get(platform)
        if not p:
            continue
        title = p.get("title", "")
        if "title_max" in rules and len(title) > rules["title_max"]:
            issues.append(f"{platform}: title has {len(title)} characters; maximum is {rules['title_max']}")
        tags = p.get("tags", [])
        if "hashtags_max" in rules:
            count = len([t for t in tags if t.startswith("#")]) + len(hashtags(p.get("body", "")))
            if count > rules["hashtags_max"]:
                issues.append(
                    f"{platform}: {count} hashtags; maximum is {rules['hashtags_max']}. "
                    "Write additional topics as plain text."
                )
        if platform == "xiaohongshu":
            for t in tags:
                if len(hashtags(t)) > 1 or re.search(r"\S#", t):
                    issues.append("xiaohongshu: separate topics with spaces")
            if re.search(r"\S#", p.get("body", "")):
                issues.append("xiaohongshu: separate topics in the body with spaces")
        if platform == "shipinhao":
            short = p.get("short_title", title)
            if len(short) > rules["short_title_max"]:
                issues.append(
                    f"shipinhao: short title has {len(short)} characters; "
                    f"maximum is {rules['short_title_max']}"
                )
            if "，" in short:
                issues.append("shipinhao: short title must not contain the Chinese comma ，")
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("storyboard", nargs="+", help="One or more storyboard JSON files")
    a = ap.parse_args()
    failed = False
    for name in a.storyboard:
        path = Path(name)
        sb = json.loads(path.read_text(encoding="utf-8"))
        issues = validate_copy(sb.get("copy", {}))
        if issues:
            failed = True
            print(f"{path}: {len(issues)} issue(s)")
            for issue in issues:
                print("  - " + issue)
        else:
            print(f"{path}: publishing copy OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
