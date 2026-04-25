#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}


def is_image_file(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXTS


def remove_image_lines(text: str) -> tuple[str, int]:
    pattern = re.compile(r"!\[[^\]]*\]\((<[^>]+>|[^)]+)\)")
    count = len(pattern.findall(text))
    cleaned = pattern.sub("", text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).rstrip() + "\n"
    return cleaned, count


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    md_changed = 0
    img_deleted = 0

    for md in root.rglob("*.md"):
        original = md.read_text(encoding="utf-8")
        cleaned, removed = remove_image_lines(original)
        if removed:
            md.write_text(cleaned, encoding="utf-8")
            md_changed += 1

    for resource_dir in root.glob("*.resources"):
        for file in resource_dir.rglob("*"):
            if file.is_file() and is_image_file(file):
                file.unlink()
                img_deleted += 1

    print(f"Updated {md_changed} markdown files and deleted {img_deleted} image files under {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
