#!/usr/bin/env python3
"""Post-process and validate Evernote HTML imports for Obsidian."""

from __future__ import annotations

import json
import base64
import hashlib
import re
import subprocess
import sys
from pathlib import Path


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".svg", ".ico"}
MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/tiff": ".tif",
    "image/bmp": ".bmp",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
    "application/pdf": ".pdf",
}
DATA_URI_EXT = {
    "jpeg": ".jpg",
    "jpg": ".jpg",
    "png": ".png",
    "gif": ".gif",
    "webp": ".webp",
    "bmp": ".bmp",
    "tiff": ".tif",
    "svg+xml": ".svg",
    "x-icon": ".ico",
    "vnd.microsoft.icon": ".ico",
}

WIKI_LINK_RE = re.compile(r"(!?)\[\[([^\]|#]+)((?:#[^\]|]+)?(?:\|[^\]]+)?)\]\]")
MINDMAP_RE = re.compile(r"^\s*\{\"id\":\"1\"", re.M)
DATA_URI_RE = re.compile(
    r"data:(?:image/(?P<mime>[a-zA-Z0-9.+-]+))?;base64,"
    r"(?P<data>[A-Za-z0-9+/]+={0,2})"
    r"(?=(?:data:(?:image/|;base64,)|https?://|\]\(|\)|\s|$))"
)
MARKDOWN_LINK_WITH_DATA_RE = re.compile(r"\[([^\]]*data:(?:image/|;base64,)[^\]]*)\]\(([^)\s]+)\)")


def file_mime(path: Path) -> str:
    result = subprocess.run(
        ["file", "--brief", "--mime-type", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip()


def unique_target(path: Path, name: str) -> Path:
    target = path.with_name(name)
    if not target.exists() or target == path:
        return target
    base = target.stem
    ext = target.suffix
    n = 2
    while True:
        candidate = target.with_name(f"{base}-{n}{ext}")
        if not candidate.exists():
            return candidate
        n += 1


def clean_attachment_name(path: Path) -> str | None:
    tail = re.match(
        r"^(?P<base>.+?)(?P<ext>\.jpe?g|\.png|\.gif|\.webp|\.bmp|\.tiff?)!\d+(?P<trail>\.jpe?g|\.png|\.gif|\.webp|\.bmp|\.tiff?)?$",
        path.name,
        re.I,
    )
    if tail:
        return tail.group("base") + tail.group("ext").lower()

    mid = re.match(
        r"^(?P<base>.+?)!\d+(?P<ext>\.jpe?g|\.png|\.gif|\.webp|\.bmp|\.tiff?|\.svg)$",
        path.name,
        re.I,
    )
    if mid:
        return mid.group("base") + mid.group("ext").lower()

    if path.suffix.lower() not in IMAGE_EXTS and path.suffix.lower() != ".pdf":
        ext = MIME_EXT.get(file_mime(path))
        if ext:
            return path.name + ext

    return None


def rename_attachments(asset_root: Path, vault_root: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path in sorted(asset_root.rglob("*")):
        if not path.is_file():
            continue
        new_name = clean_attachment_name(path)
        if not new_name or new_name == path.name:
            continue
        target = unique_target(path, new_name)
        old_rel = path.relative_to(vault_root).as_posix()
        new_rel = target.relative_to(vault_root).as_posix()
        path.rename(target)
        mapping[old_rel] = new_rel
    return mapping


def update_links(note_root: Path, mapping: dict[str, str]) -> tuple[int, int]:
    updated_files = 0
    updated_links = 0

    for md in note_root.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")

        def repl(match: re.Match[str]) -> str:
            nonlocal updated_links
            bang, target, suffix = match.group(1), match.group(2), match.group(3)
            new_target = mapping.get(target)
            if new_target:
                updated_links += 1
                return f"{bang}[[{new_target}{suffix}]]"
            return match.group(0)

        new_text = WIKI_LINK_RE.sub(repl, text)
        if new_text != text:
            md.write_text(new_text, encoding="utf-8")
            updated_files += 1

    return updated_files, updated_links


def safe_stem(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|]", "_", value).strip()
    value = re.sub(r"\s+", " ", value)
    return value[:80] or "embedded-image"


def write_data_image(match: re.Match[str], md: Path, data_root: Path, vault_root: Path, index: int) -> str:
    payload = base64.b64decode(match.group("data"), validate=True)
    mime = (match.group("mime") or "").lower()
    ext = DATA_URI_EXT.get(mime)
    if ext is None:
        if payload.startswith(b"\x89PNG\r\n\x1a\n"):
            ext = ".png"
        elif payload.startswith(b"\xff\xd8\xff"):
            ext = ".jpg"
        elif payload.startswith((b"GIF87a", b"GIF89a")):
            ext = ".gif"
        elif payload.startswith(b"\x00\x00\x01\x00"):
            ext = ".ico"
        else:
            ext = ".bin"
    digest = hashlib.sha1(payload).hexdigest()[:12]
    name = f"{safe_stem(md.stem)}-{index:03d}-{digest}{ext}"
    target = data_root / name
    if not target.exists():
        target.write_bytes(payload)
    return target.relative_to(vault_root).as_posix()


def extract_data_images(note_root: Path, asset_root: Path, vault_root: Path) -> tuple[int, int]:
    data_root = asset_root / "_data_images"
    changed_files = 0
    extracted_images = 0

    for md in note_root.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        if "data:image/" not in text and "data:;base64," not in text:
            continue

        data_root.mkdir(parents=True, exist_ok=True)
        image_index = 0

        def next_image(data_match: re.Match[str]) -> str:
            nonlocal image_index, extracted_images
            image_index += 1
            rel = write_data_image(data_match, md, data_root, vault_root, image_index)
            extracted_images += 1
            return rel

        def replace_markdown_link(match: re.Match[str]) -> str:
            label, href = match.group(1), match.group(2)
            embeds: list[str] = []

            def collect(data_match: re.Match[str]) -> str:
                embeds.append(f"![[{next_image(data_match)}]]")
                return ""

            clean_label = DATA_URI_RE.sub(collect, label)
            clean_label = clean_label.replace(href, "")
            clean_label = re.sub(r"\s+", " ", clean_label).strip(" \t-:：|")
            if not clean_label:
                clean_label = href
            if not embeds:
                return match.group(0)
            return f"[{clean_label}]({href})\n\n" + "\n\n".join(embeds)

        new_text = MARKDOWN_LINK_WITH_DATA_RE.sub(replace_markdown_link, text)

        def replace_standalone(data_match: re.Match[str]) -> str:
            return f"![[{next_image(data_match)}]]"

        new_text = DATA_URI_RE.sub(replace_standalone, new_text)
        if new_text != text:
            md.write_text(new_text, encoding="utf-8")
            changed_files += 1

    return changed_files, extracted_images


def split_frontmatter(text: str) -> tuple[str, str]:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[: end + 5], text[end + 5 :]
    return "", text


def children_of(node: dict) -> list[dict]:
    children: list[dict] = []
    for key in ("children", "_children"):
        value = node.get(key)
        if isinstance(value, list):
            children.extend(child for child in value if isinstance(child, dict))
    return children


def clean_text(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).replace("\r", " ").replace("\n", " ").split()).strip()


def render_node(node: dict, depth: int = 0) -> list[str]:
    name = clean_text(node.get("name")) or "Untitled node"
    lines = [f"{'  ' * depth}- {name}"]
    for child in children_of(node):
        lines.extend(render_node(child, depth + 1))
    return lines


def convert_mindmap_json(note_root: Path) -> int:
    converted = 0
    decoder = json.JSONDecoder()
    for md in note_root.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        if not MINDMAP_RE.search(text):
            continue
        frontmatter, body = split_frontmatter(text)
        start = body.find("{")
        if start == -1:
            continue
        try:
            obj, end = decoder.raw_decode(body[start:])
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue

        before = body[:start].strip()
        after = body[start + end :].strip()
        title = clean_text(obj.get("name")) or md.stem
        lines: list[str] = []
        if before:
            lines.extend([before, ""])
        lines.extend([f"## {title}", ""])
        lines.extend(render_node(obj))
        if after:
            lines.extend(["", "## 原始补充内容", "", after])
        md.write_text(frontmatter + "\n" + "\n".join(lines).rstrip() + "\n", encoding="utf-8")
        converted += 1
    return converted


def validate(note_root: Path, vault_root: Path) -> list[str]:
    problems: list[str] = []
    images: set[Path] = set()

    for md in note_root.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        if "data:image/" in text or ";base64," in text:
            problems.append(f"data image remains\t{md}")
        if MINDMAP_RE.search(text) or '"isFolded"' in text or '"realW"' in text or '"realH"' in text:
            problems.append(f"raw mindmap JSON remains\t{md}")
        for match in WIKI_LINK_RE.finditer(text):
            bang, target = match.group(1), match.group(2)
            if not target.startswith("_attachments/"):
                continue
            path = vault_root / target
            if not path.exists():
                problems.append(f"missing attachment\t{md}\t{target}")
                continue
            if bang:
                if path.suffix.lower() not in IMAGE_EXTS:
                    problems.append(f"embedded non-image suffix\t{md}\t{target}")
                else:
                    images.add(path)
                if re.search(r"!\d+(?:\.|$)", path.name):
                    problems.append(f"url-size suffix remains\t{md}\t{target}")

    for path in sorted(images):
        if path.suffix.lower() == ".svg":
            continue
        mime = file_mime(path)
        if not mime.startswith("image/"):
            problems.append(f"image mime problem\t{path}\t{mime}")

    return problems


def main() -> int:
    if len(sys.argv) != 4:
        print("Usage: postprocess_obsidian_import.py <note-root> <asset-root> <vault-root>", file=sys.stderr)
        return 2

    note_root = Path(sys.argv[1])
    asset_root = Path(sys.argv[2])
    vault_root = Path(sys.argv[3])

    mapping = rename_attachments(asset_root, vault_root)
    updated_files, updated_links = update_links(note_root, mapping)
    data_files, data_images = extract_data_images(note_root, asset_root, vault_root)
    converted = convert_mindmap_json(note_root)
    problems = validate(note_root, vault_root)

    print(f"renamed_attachments={len(mapping)}")
    print(f"updated_markdown_files={updated_files}")
    print(f"updated_links={updated_links}")
    print(f"data_image_markdown_files={data_files}")
    print(f"data_images_extracted={data_images}")
    print(f"converted_mindmaps={converted}")
    print(f"problems={len(problems)}")
    for problem in problems[:100]:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
