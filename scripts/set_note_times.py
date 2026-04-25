#!/usr/bin/env python3
"""
Set macOS file creation/modification times from Obsidian frontmatter.

Supported keys:
- created
- created_at
- createdAt
- updated
- updated_at
- updatedAt
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CREATED_KEYS = ("created", "created_at", "createdAt")
UPDATED_KEYS = ("updated", "updated_at", "updatedAt", "modified", "modified_at", "modifiedAt")


def resolve_timezone(name: str | None):
    if not name or name == "local":
        return datetime.now().astimezone().tzinfo
    return ZoneInfo(name)


def read_frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}
    block = text[4:end]
    data: dict[str, str] = {}
    for line in block.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.+?)\s*$", line)
        if match:
            key, value = match.groups()
            data[key] = value.strip().strip("'").strip('"')
    return data


def parse_dt(raw: str, target_tz) -> datetime | None:
    value = raw.strip()
    candidates = [
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S %z",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%Y%m%dT%H%M%SZ",
    ]
    if value.endswith("Z") and "%z" not in value:
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(target_tz)
        except ValueError:
            pass
    for fmt in candidates:
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is not None:
                return dt.astimezone(target_tz)
            return dt.replace(tzinfo=target_tz)
        except ValueError:
            continue
    return None


def first_datetime(metadata: dict[str, str], keys: tuple[str, ...], target_tz) -> datetime | None:
    for key in keys:
        raw = metadata.get(key)
        if not raw:
            continue
        dt = parse_dt(raw, target_tz)
        if dt:
            return dt
    return None


def set_times(path: Path, created: datetime | None, updated: datetime | None, target_tz) -> None:
    if created:
        created_str = created.astimezone(target_tz).strftime("%m/%d/%Y %H:%M:%S")
        subprocess.run(["/usr/bin/SetFile", "-d", created_str, str(path)], check=False)
    if updated:
        updated = updated.astimezone(target_tz)
        updated_str = updated.strftime("%m/%d/%Y %H:%M:%S")
        subprocess.run(["/usr/bin/SetFile", "-m", updated_str, str(path)], check=False)
        os.utime(path, (updated.timestamp(), updated.timestamp()))


def main() -> int:
    args = sys.argv[1:]
    timezone_name = "local"
    if "--timezone" in args:
        idx = args.index("--timezone")
        try:
            timezone_name = args[idx + 1]
        except IndexError:
            print("--timezone requires a value such as local or Europe/Berlin", file=sys.stderr)
            return 2
        del args[idx : idx + 2]
    target_tz = resolve_timezone(timezone_name)

    root = Path(args[0]) if args else Path.cwd()
    if not root.exists():
        print(f"Path not found: {root}", file=sys.stderr)
        return 1

    changed = 0
    for md in root.rglob("*.md"):
        metadata = read_frontmatter(md)
        if not metadata:
            continue
        created = first_datetime(metadata, CREATED_KEYS, target_tz)
        updated = first_datetime(metadata, UPDATED_KEYS, target_tz) or created
        if not created and not updated:
            continue
        set_times(md, created, updated, target_tz)
        changed += 1

    print(f"Updated timestamps for {changed} markdown files under {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
