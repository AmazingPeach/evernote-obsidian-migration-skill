#!/usr/bin/env python3
"""
Convert Evernote-exported HTML/XHTML files into Obsidian-friendly Markdown.

This is a lightweight importer for the HTML export path when ENEX is not
available. It preserves title and selected metadata as frontmatter.
"""

from __future__ import annotations

import html
import argparse
import re
import shutil
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag


def sanitize_filename(name: str) -> str:
    name = re.sub(r"[\\/:*?\"<>|]", "_", name).strip()
    name = re.sub(r"[\[\]]", "_", name).strip()
    return name or "Untitled"


def quote_yaml(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def get_meta(root: ET.Element) -> dict[str, str]:
    meta: dict[str, str] = {}
    for elem in root.findall(".//meta"):
        key = elem.attrib.get("name")
        value = elem.attrib.get("content", "")
        if key:
            meta[key] = value
    return meta


def text_content(elem: ET.Element) -> str:
    parts: list[str] = []
    if elem.text:
        parts.append(elem.text)
    for child in list(elem):
        parts.append(text_content(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def local_name(tag: str) -> str:
    return tag.lower().split("}")[-1]


def normalize_href(value: str) -> str:
    return urllib.parse.unquote(value)


def rewrite_local_path(value: str) -> str:
    if not value or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value):
        return value
    parts = value.split("/")
    if not parts:
        return value
    parts = [sanitize_filename(part) for part in parts]
    return "/".join(parts)


def format_markdown_destination(value: str) -> str:
    if not value:
        return value
    # Local paths with spaces should be wrapped so Markdown doesn't truncate them.
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value):
        return value
    if any(ch.isspace() for ch in value):
        return f"<{value}>"
    return value


def is_url(value: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value))


def build_local_target(raw_value: str, resource_targets: dict[str, str]) -> str:
    value = rewrite_local_path(normalize_href(raw_value)).strip()
    if not value or is_url(value):
        return value
    parts = value.split("/", 1)
    if len(parts) == 2 and parts[0] in resource_targets:
        return resource_targets[parts[0]] + "/" + parts[1]
    return value


def is_vault_link(value: str) -> bool:
    return bool(value) and not is_url(value) and not value.startswith("/")


def unique_directory(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.name}-{n}")
        if not candidate.exists():
            return candidate
        n += 1


def inline_markdown(elem: ET.Element, resource_targets: dict[str, str]) -> str:
    tag = local_name(elem.tag)
    pieces: list[str] = []

    if tag == "br":
        return "\n"
    if tag == "img":
        src = build_local_target(elem.attrib.get("src", ""), resource_targets)
        if src.startswith("data:") or not src:
            return ""
        if is_vault_link(src):
            return f"![[{src}]]"
        return f"![]({format_markdown_destination(src)})"
    if tag == "a":
        href = build_local_target(elem.attrib.get("href", ""), resource_targets)
        label = html.unescape(text_content(elem)).strip() or href
        if href:
            if is_vault_link(href):
                return f"[[{href}|{label}]]"
            return f"[{label}]({format_markdown_destination(href)})"

    if elem.text:
        pieces.append(html.unescape(elem.text))
    for child in list(elem):
        pieces.append(inline_markdown(child, resource_targets))
        if child.tail:
            pieces.append(html.unescape(child.tail))

    text = "".join(pieces)
    if tag in {"b", "strong"}:
        stripped = text.strip()
        return f"**{stripped}**" if stripped else text
    if tag in {"i", "em"}:
        stripped = text.strip()
        return f"*{stripped}*" if stripped else text
    return text


def block_markdown(elem: ET.Element, resource_targets: dict[str, Path]) -> list[str]:
    tag = local_name(elem.tag)
    lines: list[str] = []

    if tag in {"div", "p"}:
        text = inline_markdown(elem, resource_targets).strip()
        if text:
            lines.append(text)
        return lines
    if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        text = inline_markdown(elem, resource_targets).strip()
        if text:
            lines.append(f"{'#' * int(tag[1])} {text}")
        return lines
    if tag == "ul":
        for li in elem.findall("./{*}li") + elem.findall("./li"):
            item = inline_markdown(li, resource_targets).strip()
            if item:
                lines.append(f"- {item}")
        return lines
    if tag == "ol":
        n = 1
        for li in elem.findall("./{*}li") + elem.findall("./li"):
            item = inline_markdown(li, resource_targets).strip()
            if item:
                lines.append(f"{n}. {item}")
                n += 1
        return lines
    if tag == "hr":
        return ["---"]

    text = inline_markdown(elem, resource_targets).strip()
    if text:
        lines.append(text)
    return lines


def body_to_markdown(body: ET.Element, resource_targets: dict[str, Path]) -> str:
    blocks: list[str] = []
    for child in list(body):
        blocks.extend(block_markdown(child, resource_targets))
    return "\n\n".join(block for block in blocks if block.strip())


def get_soup_meta(soup: BeautifulSoup) -> dict[str, str]:
    meta: dict[str, str] = {}
    for elem in soup.find_all("meta"):
        key = elem.get("name")
        value = elem.get("content", "")
        if key:
            meta[str(key)] = str(value)
    return meta


def soup_text_content(elem: Tag) -> str:
    return html.unescape(elem.get_text("", strip=False))


def soup_inline_markdown(elem, resource_targets: dict[str, str]) -> str:
    if isinstance(elem, NavigableString):
        return html.unescape(str(elem))
    if not isinstance(elem, Tag):
        return ""

    tag = elem.name.lower()
    if tag == "br":
        return "\n"
    if tag == "img":
        src = build_local_target(str(elem.get("src", "")), resource_targets)
        if src.startswith("data:") or not src:
            return ""
        if is_vault_link(src):
            return f"![[{src}]]"
        return f"![]({format_markdown_destination(src)})"
    if tag == "a":
        href = build_local_target(str(elem.get("href", "")), resource_targets)
        label = soup_text_content(elem).strip() or href
        if href:
            if is_vault_link(href):
                return f"[[{href}|{label}]]"
            return f"[{label}]({format_markdown_destination(href)})"

    text = "".join(soup_inline_markdown(child, resource_targets) for child in elem.children)
    if tag in {"b", "strong"}:
        stripped = text.strip()
        return f"**{stripped}**" if stripped else text
    if tag in {"i", "em"}:
        stripped = text.strip()
        return f"*{stripped}*" if stripped else text
    return text


def soup_block_markdown(elem, resource_targets: dict[str, str]) -> list[str]:
    if isinstance(elem, NavigableString):
        text = html.unescape(str(elem)).strip()
        return [text] if text else []
    if not isinstance(elem, Tag):
        return []

    tag = elem.name.lower()
    if tag in {"div", "p", "section", "article"}:
        text = soup_inline_markdown(elem, resource_targets).strip()
        return [text] if text else []
    if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        text = soup_inline_markdown(elem, resource_targets).strip()
        return [f"{'#' * int(tag[1])} {text}"] if text else []
    if tag == "ul":
        lines: list[str] = []
        for li in elem.find_all("li", recursive=False):
            item = soup_inline_markdown(li, resource_targets).strip()
            if item:
                lines.append(f"- {item}")
        return lines
    if tag == "ol":
        lines = []
        for n, li in enumerate(elem.find_all("li", recursive=False), 1):
            item = soup_inline_markdown(li, resource_targets).strip()
            if item:
                lines.append(f"{n}. {item}")
        return lines
    if tag == "hr":
        return ["---"]

    text = soup_inline_markdown(elem, resource_targets).strip()
    return [text] if text else []


def soup_body_to_markdown(body: Tag, resource_targets: dict[str, str]) -> str:
    blocks: list[str] = []
    for child in body.children:
        blocks.extend(soup_block_markdown(child, resource_targets))
    return "\n\n".join(block for block in blocks if block.strip())


def copy_resources(
    src: Path,
    out_dir: Path,
    asset_root: Path | None,
    vault_root: Path | None,
    overwrite_existing: bool,
) -> dict[str, str]:
    resource_dir = src.with_suffix(src.suffix + ".resources")
    if not resource_dir.exists():
        resource_dir = src.parent / f"{src.stem}.resources"
    if not resource_dir.exists():
        return {}
    target_parent = asset_root / sanitize_filename(src.parent.name) if asset_root else out_dir
    target_parent.mkdir(parents=True, exist_ok=True)
    target = target_parent / sanitize_filename(resource_dir.name)
    if target.exists():
        if overwrite_existing:
            shutil.rmtree(target)
        else:
            target = unique_directory(target)
    shutil.copytree(resource_dir, target)
    for path in sorted(target.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        sanitized = sanitize_filename(path.name)
        if sanitized != path.name:
            path.rename(path.with_name(sanitized))
    if vault_root:
        try:
            link_target = target.relative_to(vault_root)
            return {sanitize_filename(resource_dir.name): link_target.as_posix()}
        except ValueError:
            pass
    return {sanitize_filename(resource_dir.name): str(target)}


def parse_html(src: Path) -> ET.Element:
    try:
        return ET.parse(src).getroot()
    except ET.ParseError:
        raw = src.read_text(encoding="utf-8", errors="ignore")
        repaired = html.unescape(raw)
        return ET.fromstring(repaired)


def convert_file(src: Path, out_dir: Path, asset_root: Path | None, vault_root: Path | None) -> Path:
    root = parse_html(src)
    title = root.findtext("./head/title") or src.stem
    meta = get_meta(root)
    resource_targets = copy_resources(src, out_dir, asset_root, vault_root, overwrite_existing=False)
    body = root.find("./body")
    body_md = body_to_markdown(body, resource_targets) if body is not None else ""

    frontmatter_lines = ["---", f"title: {quote_yaml(title)}"]
    for key in ("author", "created", "updated", "source", "source-application"):
        value = meta.get(key)
        if value:
            yaml_key = key.replace("-", "_")
            frontmatter_lines.append(f"{yaml_key}: {quote_yaml(value)}")
    frontmatter_lines.append("---")
    frontmatter = "\n".join(frontmatter_lines)

    output = out_dir / f"{sanitize_filename(title)}.md"
    output.write_text(f"{frontmatter}\n\n{body_md}\n", encoding="utf-8")
    return output


def unique_output_path(out_dir: Path, title: str, used_paths: set[Path]) -> Path:
    base = sanitize_filename(title)
    output = out_dir / f"{base}.md"
    if output not in used_paths:
        used_paths.add(output)
        return output
    n = 2
    while True:
        output = out_dir / f"{base} {n}.md"
        if output not in used_paths:
            used_paths.add(output)
            return output
        n += 1


def convert_file_soup(
    src: Path,
    out_dir: Path,
    asset_root: Path | None,
    vault_root: Path | None,
    used_paths: set[Path],
    overwrite_existing: bool,
) -> Path:
    raw = src.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(raw, "html.parser")
    title = soup.title.get_text("", strip=True) if soup.title else src.stem
    meta = get_soup_meta(soup)
    resource_targets = copy_resources(src, out_dir, asset_root, vault_root, overwrite_existing)
    body = soup.body or soup
    body_md = soup_body_to_markdown(body, resource_targets)

    frontmatter_lines = ["---", f"title: {quote_yaml(title)}"]
    for key in ("author", "created", "updated", "source", "source-application"):
        value = meta.get(key)
        if value:
            yaml_key = key.replace("-", "_")
            frontmatter_lines.append(f"{yaml_key}: {quote_yaml(value)}")
    frontmatter_lines.append("---")
    frontmatter = "\n".join(frontmatter_lines)

    output = unique_output_path(out_dir, title, used_paths)
    output.write_text(f"{frontmatter}\n\n{body_md}\n", encoding="utf-8")
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("html_or_dir", help="Evernote HTML file or directory")
    parser.add_argument("output_dir", help="Obsidian Markdown output directory")
    parser.add_argument("asset_root_dir", nargs="?", help="Centralized attachment root directory")
    parser.add_argument("vault_root_dir", nargs="?", help="Obsidian vault root directory")
    parser.add_argument(
        "--overwrite-existing-resources",
        action="store_true",
        help="Delete and replace an existing copied .resources folder instead of creating a suffixed copy",
    )
    args = parser.parse_args()

    src = Path(args.html_or_dir)
    out_dir = Path(args.output_dir)
    asset_root = Path(args.asset_root_dir) if args.asset_root_dir else None
    vault_root = Path(args.vault_root_dir) if args.vault_root_dir else None
    out_dir.mkdir(parents=True, exist_ok=True)
    if asset_root:
        asset_root.mkdir(parents=True, exist_ok=True)

    files = [src] if src.is_file() else sorted(
        file for file in src.rglob("*.html") if file.name != "index.html"
    )
    if not files:
        print(f"No HTML files found under {src}", file=sys.stderr)
        return 1

    used_paths: set[Path] = set()
    for file in files:
        output = convert_file_soup(
            file,
            out_dir,
            asset_root,
            vault_root,
            used_paths,
            args.overwrite_existing_resources,
        )
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
