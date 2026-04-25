#!/usr/bin/env python3
"""
Final cleanup and validation for Evernote/印象笔记 Obsidian migrations.

Examples:
  python3 validate_obsidian_migration.py "$HOME/Documents/Obsidian Vault" "Evernote Import"
  python3 validate_obsidian_migration.py "$HOME/Documents/Obsidian Vault" "Evernote Import" --delete-empty --normalize-frontmatter-time --set-obsidian-sort
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def resolve_timezone(name: str | None):
    if not name or name == "local":
        return datetime.now().astimezone().tzinfo
    return ZoneInfo(name)


DATE_KEYS = {
    "created",
    "created_at",
    "createdAt",
    "updated",
    "updated_at",
    "updatedAt",
    "modified",
    "modified_at",
    "modifiedAt",
}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".svg", ".ico"}
WIKI_LINK = re.compile(r"(?<!\\)(!?)\[\[([^\]|#]+)((?:#[^\]|]+)?(?:\|[^\]]+)?)\]\]")
DATE_LINE = re.compile(
    r"^(created|created_at|createdAt|updated|updated_at|updatedAt|modified|modified_at|modifiedAt):\s*(.+?)\s*$",
    re.M,
)


def split_frontmatter(text: str) -> tuple[str, str]:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[: end + 5], text[end + 5 :]
    return "", text


def frontmatter_title(frontmatter: str) -> str:
    match = re.search(r"^title:\s*(.*?)\s*$", frontmatter, re.M)
    if not match:
        return ""
    return match.group(1).strip().strip('"').strip("'")


def normalize_body_line(line: str) -> str:
    line = line.strip()
    line = re.sub(r"^#{1,6}\s+", "", line)
    line = re.sub(r"^[>*\-+\d.\s]+", "", line)
    line = line.strip().strip('"').strip("'")
    return re.sub(r"\s+", " ", line)


def is_empty_or_title_only(path: Path, text: str) -> bool:
    frontmatter, body = split_frontmatter(text)
    title = frontmatter_title(frontmatter) or path.stem
    lines = [normalize_body_line(line) for line in body.splitlines() if normalize_body_line(line)]
    if not lines:
        return True
    title_set = {normalize_body_line(title), normalize_body_line(path.stem)}
    return len(lines) <= 2 and all(line in title_set for line in lines)


def parse_dt(raw: str, target_tz) -> datetime | None:
    value = raw.strip().strip('"').strip("'")
    formats = [
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S %z",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S %z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y%m%dT%H%M%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ]
    for fmt in formats:
        try:
            if fmt.endswith("Z"):
                dt = datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
            else:
                dt = datetime.strptime(value, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=target_tz)
            return dt.astimezone(target_tz)
        except ValueError:
            continue
    return None


def normalize_frontmatter_time(text: str, target_tz) -> tuple[str, int]:
    frontmatter, body = split_frontmatter(text)
    if not frontmatter:
        return text, 0

    changed = 0
    lines: list[str] = []
    for line in frontmatter.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):(\s*)(.+?)(\s*)$", line)
        if match and match.group(1) in DATE_KEYS:
            dt = parse_dt(match.group(3), target_tz)
            if dt:
                new_line = f'{match.group(1)}:{match.group(2)}"{dt.strftime("%Y-%m-%d %H:%M:%S %z")}"'
                if new_line != line:
                    changed += 1
                lines.append(new_line)
                continue
        lines.append(line)

    if not changed:
        return text, 0
    return "\n".join(lines) + "\n" + body, changed


def set_modified_sort(vault: Path) -> int:
    workspace = vault / ".obsidian" / "workspace.json"
    if not workspace.exists():
        return 0
    data = json.loads(workspace.read_text(encoding="utf-8"))
    changed = 0

    def walk(node: object) -> None:
        nonlocal changed
        if isinstance(node, dict):
            state = node.get("state")
            if isinstance(state, dict) and state.get("type") == "file-explorer":
                inner = state.setdefault("state", {})
                if inner.get("sortOrder") != "byModifiedTimeReverse":
                    inner["sortOrder"] = "byModifiedTimeReverse"
                    changed += 1
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    if changed:
        workspace.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def set_file_mtime_from_frontmatter(path: Path, text: str, target_tz) -> bool:
    values = {match.group(1): match.group(2).strip().strip('"').strip("'") for match in DATE_LINE.finditer(text)}
    raw = values.get("updated") or values.get("updated_at") or values.get("updatedAt")
    raw = raw or values.get("modified") or values.get("modified_at") or values.get("modifiedAt")
    raw = raw or values.get("created") or values.get("created_at") or values.get("createdAt")
    if not raw:
        return False
    dt = parse_dt(raw, target_tz)
    if not dt:
        return False
    dt = dt.astimezone(target_tz)
    os.utime(path, (dt.timestamp(), dt.timestamp()))
    return True


def validate(vault: Path, roots: list[Path], delete_empty: bool, normalize_time: bool, target_tz) -> tuple[dict[str, int], list[str]]:
    stats = {
        "md_files": 0,
        "empty_or_title_only_deleted": 0,
        "empty_or_title_only_remaining": 0,
        "frontmatter_time_files_rewritten": 0,
        "frontmatter_time_fields_rewritten": 0,
        "file_mtimes_backfilled": 0,
        "attachment_links": 0,
        "embedded_images": 0,
        "unique_embedded_images": 0,
        "evernote_protocol_files": 0,
        "legacy_resource_files": 0,
        "raw_mindmap_json_files": 0,
        "missing_note_links": 0,
        "problems": 0,
    }
    problems: list[str] = []

    md_files = [md for root in roots for md in root.rglob("*.md")]
    all_stems: dict[str, list[Path]] = {}
    all_paths: dict[str, Path] = {}
    for md in md_files:
        all_stems.setdefault(md.stem, []).append(md)
        all_paths[md.relative_to(vault).with_suffix("").as_posix()] = md

    images: set[Path] = set()
    for md in md_files:
        if not md.exists():
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        if is_empty_or_title_only(md, text):
            if delete_empty:
                md.unlink()
                stats["empty_or_title_only_deleted"] += 1
                continue
            stats["empty_or_title_only_remaining"] += 1
            problems.append(f"empty_or_title_only {md}")

        if normalize_time:
            new_text, field_changes = normalize_frontmatter_time(text, target_tz)
            if field_changes:
                md.write_text(new_text, encoding="utf-8")
                text = new_text
                stats["frontmatter_time_files_rewritten"] += 1
                stats["frontmatter_time_fields_rewritten"] += field_changes
            if set_file_mtime_from_frontmatter(md, text, target_tz):
                stats["file_mtimes_backfilled"] += 1

        stats["md_files"] += 1
        if "evernote:///" in text:
            stats["evernote_protocol_files"] += 1
            problems.append(f"evernote_protocol {md}")
        if ".resources/" in text and "_attachments/evernote/" not in text:
            stats["legacy_resource_files"] += 1
            problems.append(f"legacy_resource {md}")
        if any(marker in text for marker in ['{"id":"1"', '"isFolded"', '"realW"', '"realH"']):
            stats["raw_mindmap_json_files"] += 1
            problems.append(f"raw_mindmap_json {md}")

        for match in WIKI_LINK.finditer(text):
            bang, target = match.group(1), match.group(2)
            if target.startswith("_attachments/"):
                stats["attachment_links"] += 1
                attachment = vault / target
                if not attachment.exists():
                    problems.append(f"missing_attachment {md} -> {target}")
                    continue
                if bang:
                    stats["embedded_images"] += 1
                    if attachment.suffix.lower() not in IMAGE_EXTS:
                        problems.append(f"bad_image_suffix {md} -> {target}")
                    else:
                        images.add(attachment)
            elif not target.startswith("#"):
                note_target = target.split("#", 1)[0]
                if note_target and note_target not in all_paths and note_target not in all_stems:
                    stats["missing_note_links"] += 1
                    problems.append(f"missing_note_link {md} -> {target}")

    for image in images:
        if image.suffix.lower() == ".svg":
            continue
        mime = subprocess.run(["file", "--brief", "--mime-type", str(image)], capture_output=True, text=True).stdout.strip()
        if not mime.startswith("image/"):
            problems.append(f"image_mime {image} {mime}")

    stats["unique_embedded_images"] = len(images)
    stats["problems"] = len(problems)
    return stats, problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("vault", help="Obsidian vault path")
    parser.add_argument("roots", nargs="*", help="Note roots relative to the vault or absolute paths")
    parser.add_argument("--delete-empty", action="store_true", help="Delete frontmatter-only and title-only Markdown files")
    parser.add_argument("--normalize-frontmatter-time", action="store_true", help="Normalize frontmatter times to the target timezone")
    parser.add_argument("--timezone", default="local", help="IANA timezone for naive timestamps and normalized output, or 'local' for the system timezone")
    parser.add_argument("--set-obsidian-sort", action="store_true", help="Set Obsidian file explorer sort to recent modified time")
    args = parser.parse_args()

    vault = Path(args.vault).expanduser().resolve()
    roots = [(Path(root) if Path(root).is_absolute() else vault / root).expanduser().resolve() for root in args.roots]
    if not roots:
        roots = [p for p in vault.iterdir() if p.is_dir() and p.name not in {".obsidian", "_attachments", "_Evernote Migration"}]

    missing_roots = [root for root in roots if not root.exists()]
    if missing_roots:
        for root in missing_roots:
            print(f"missing_root {root}")
        return 2

    target_tz = resolve_timezone(args.timezone)
    stats, problems = validate(vault, roots, args.delete_empty, args.normalize_frontmatter_time, target_tz)
    if args.set_obsidian_sort:
        stats["obsidian_sort_entries_updated"] = set_modified_sort(vault)

    for key, value in stats.items():
        print(key, value)
    for problem in problems[:100]:
        print("PROBLEM", problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
