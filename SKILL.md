---
name: evernote-obsidian-migration
description: Use this skill when migrating notes from Evernote or 印象笔记 to Obsidian, especially when the export format is multi-page HTML with .resources folders, when notes include images, PDFs, or other attachments, or when created/updated times should be preserved. This skill standardizes import into an Obsidian vault while storing attachments in a centralized attachments directory inside the vault instead of per-note resource folders.
---

# Evernote Obsidian Migration

## Overview

Use this skill for repeatable Evernote or 印象笔记 migration work into Obsidian.

Default goals:

- Preserve note text
- Preserve created and updated metadata
- Preserve attachments such as images, PDFs, and files
- Keep the Obsidian note directory clean
- Store attachments in one centralized directory inside the Obsidian vault

## Default Paths

Unless the user says otherwise, use these defaults:

- Staging/export folder: `<vault>/_Evernote Migration`
- Obsidian note output: `<vault>/Evernote Import`
- Centralized attachment root inside the vault: `<vault>/_attachments/evernote`

When importing batches, create a clear destination such as:

- `<vault>/Evernote Import/Evernote HTML Batch 1`
- `<vault>/Evernote Import/Evernote HTML Batch 2`

## When To Use Which Path

### Preferred path

Use multi-page HTML export when the user can export from Evernote or 印象笔记 and the export contains:

- one `.html` file per note
- a matching `.resources` folder for attachments
- an optional `index.html`

This is the preferred path because it is easy to inspect, retry, and validate.

### ENEX path

If the user successfully exports `.enex`, that can be better for fidelity, but this skill currently standardizes the HTML path because it is the proven working path here.

## Standard Workflow

1. Inspect the export folder and identify:
   - note HTML files
   - `.resources` folders
   - PDFs or other attachments
2. Import HTML notes into the chosen Obsidian batch folder with:
   - `scripts/import_evernote_html.py`
3. Store attachments in the centralized attachment root inside the Obsidian vault.
   - When importing multiple top-level collections, namespace the asset root by collection, e.g. `_attachments/evernote/<collection-name>`, to avoid collisions across exports.
4. Post-process the import with:
   - `scripts/postprocess_obsidian_import.py`
5. Backfill file timestamps with:
   - `scripts/set_note_times.py`
6. Run final cleanup and strict verification over the whole imported collection, not just spot checks:
   - `scripts/validate_obsidian_migration.py`
   - delete empty Markdown files only when the user explicitly asks for deletion
   - delete title-only Markdown files only when the user explicitly asks for deletion
   - normalize frontmatter times to the user's local timezone, or to a timezone passed with `--timezone`
   - configure Obsidian file explorer sort order to recent modified time when requested
7. Verify the migration report before calling the work done:
   - source HTML count equals Markdown count
   - every `_attachments/...` wiki-link resolves inside the vault
   - every embedded image has a renderable image extension
   - every embedded image's MIME type starts with `image/`
   - no imported attachment or Markdown link contains URL-size suffixes such as `!1200`
   - no raw mind-map JSON remains in Markdown
   - no old `evernote:///` internal links remain unless intentionally preserved as plain text
   - no legacy `.resources/` links remain outside `_attachments/evernote/...`
   - no title-only or frontmatter-only notes remain after the user asks to delete empty notes

## Scripts

Use the bundled scripts instead of rewriting ad hoc logic:

- `scripts/import_evernote_html.py`
  - Converts Evernote HTML/XHTML to Markdown
  - Copies attachments to the centralized asset directory inside the vault
  - Rewrites links to Obsidian wiki-links such as `![[_attachments/evernote/...jpg]]`
- `scripts/set_note_times.py`
  - Sets macOS file created/modified times from frontmatter
  - Interprets timestamps in the user's local timezone by default
  - Supports `--timezone <IANA-timezone>`, for example `--timezone Europe/Berlin`
  - Also updates normal filesystem mtime with `os.utime`, so Obsidian's modified-time sort is reliable
- `scripts/validate_obsidian_migration.py`
  - Performs final whole-vault or multi-folder validation
  - Finds missing attachment links, bad embedded-image suffixes, non-image MIME types, raw mind-map JSON, legacy `.resources` links, old `evernote:///` links, and missing note wiki-links
  - Optionally deletes frontmatter-only and title-only Markdown files with `--delete-empty`
  - Optionally normalizes frontmatter time fields to the user's local timezone, or to `--timezone <IANA-timezone>`
  - Optionally sets Obsidian's file explorer sort order to recent modified time with `--set-obsidian-sort`
- `scripts/postprocess_obsidian_import.py`
  - Fixes imported attachment filenames so Obsidian can render them
  - Adds missing image/PDF extensions based on MIME type
  - Removes URL-size suffixes such as `image.jpeg!1200` and `image!1200.jpg`
  - Updates Markdown wiki-links by exact target path
  - Converts raw mind-map JSON blobs into readable Markdown outlines
  - Validates attachment links and embedded image MIME types
- `scripts/repair_resource_links.py`
  - Use only if older imports still contain legacy `.resources` references that need cleanup
- `scripts/remove_markdown_images.py`
  - Use only when the user explicitly wants imported images removed from Markdown and asset storage

## Commands

### Import one HTML export folder

```bash
python3 "scripts/import_evernote_html.py" "<html-export-dir>" "<obsidian-output-dir>" "<vault>/_attachments/evernote" "<vault>"
```

### Backfill note timestamps

```bash
python3 "scripts/set_note_times.py" "<obsidian-output-dir>" --timezone local
```

### Final cleanup and validation

Use `--delete-empty` only when the user explicitly asks to remove empty notes.

```bash
python3 "scripts/validate_obsidian_migration.py" "<vault>" "<note-dir-1>" "<note-dir-2>" --delete-empty --normalize-frontmatter-time --timezone local --set-obsidian-sort
```

### Post-process and validate an imported collection

```bash
python3 "scripts/postprocess_obsidian_import.py" "<obsidian-output-dir>" "<asset-root-dir>" "<vault>"
```

### Remove imported images only when explicitly requested

```bash
python3 "scripts/remove_markdown_images.py" "<obsidian-output-dir>"
```

## Important Rules

- Do not delete the original export source folder unless the user explicitly asks.
- Do not overwrite existing copied resource folders unless the user explicitly asks or passes `--overwrite-existing-resources`.
- Do not keep attachments inside each Obsidian batch folder by default.
- Store attachments inside the vault under `<vault>/_attachments/evernote` unless the user wants a different centralized location.
- Prefer Obsidian wiki-links for vault-internal attachments: `![[...]]` for images and `[[...|label]]` for PDFs/files.
- Avoid external absolute paths in note Markdown because Obsidian may not resolve or sync them reliably.
- Sanitize names containing characters such as `|` for copied asset folders and generated Markdown filenames.
- Treat raw mind-map JSON as content, not as code. Convert it to a readable nested Markdown outline and keep original `.xmind`/`.rp` files as attachment links.
- Never count a migration as complete just because links exist. Obsidian can still fail to render files named like `640`, `jpeg!1200`, or `foo!1200.jpg`; run post-processing and strict validation.
- Use the target timezone consistently for migrated note metadata and file timestamps. If frontmatter contains UTC or `Z` timestamps, convert them before backfilling file times.
- If the user asks for folder documents to be sorted by recent modified time, update Obsidian's file explorer state in `.obsidian/workspace.json` to `byModifiedTimeReverse` and make sure filesystem mtimes have been backfilled first.
- Treat frontmatter-only notes and notes whose body only repeats the title as empty only when the user explicitly asks to delete empty/title-only notes.

## Verification Checklist

After each batch, verify:

- Markdown files were created in the expected Obsidian folder
- attachments exist under `<vault>/_attachments/evernote`
- Markdown files contain working vault-internal links to `_attachments/evernote/...`
- embedded images have real image extensions and image MIME types
- no raw mind-map JSON blobs remain in Markdown
- timestamps were updated from metadata
- no old `evernote:///` internal links remain
- no legacy `.resources/` links remain outside the centralized attachment root
- no frontmatter-only or title-only empty notes remain when deletion was requested
- Obsidian file explorer sort order is `byModifiedTimeReverse` when recent-modified sorting was requested

## Known Pitfalls

- Evernote HTML can contain malformed entities; use the importer script rather than raw XML parsing.
- Resource names can contain spaces and symbols; links must be formatted carefully for Obsidian.
- Evernote Web Clipper and Yinxiang Biji Web Clipper (印象笔记网页剪藏) exports may produce image names with no extension or with URL resize suffixes such as `!1200`; Obsidian may show these as missing or as generic files even when the file exists on disk.
- Some mind-map exports appear as a single huge JSON object in Markdown; convert them to outlines.
- Generic attachment folder names can collide across top-level collections. Use namespaced asset roots for each target collection.
- Some clipped web pages flatten paragraph structure; preserve content first, then improve formatting only if the user asks.
- Some imported notes contain only frontmatter or only repeat their title in the body. These should be deleted only after the user asks for empty/title-only notes to be removed.
- Updating Markdown files can accidentally set every note's mtime to "now"; always rerun `set_note_times.py` after bulk rewriting frontmatter or links.
