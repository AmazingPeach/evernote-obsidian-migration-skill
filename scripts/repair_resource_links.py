#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from pathlib import Path


def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "Untitled"


def rewrite_resource_link(text: str) -> str:
    pattern = re.compile(r'(\()([^)]+?\.resources/[^)]+)(\))')

    def repl(match: re.Match[str]) -> str:
        path = match.group(2)
        parts = path.split("/", 1)
        if len(parts) != 2:
            return match.group(0)
        safe = sanitize_filename(parts[0]) + "/" + parts[1]
        if any(ch.isspace() for ch in safe):
            safe = f"<{safe}>"
        return f"{match.group(1)}{safe}{match.group(3)}"

    return pattern.sub(repl, text)


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    changed = 0
    for md in root.rglob("*.md"):
        original = md.read_text(encoding="utf-8")
        updated = rewrite_resource_link(original)
        if updated != original:
            md.write_text(updated, encoding="utf-8")
            changed += 1
    print(f"Rewrote resource links in {changed} markdown files under {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
