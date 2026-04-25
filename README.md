# Evernote Obsidian Migration

A reusable skill and script set for migrating Evernote or Yinxiang Biji HTML exports into an Obsidian vault.

Created by [AmazingPeach](https://github.com/AmazingPeach).

It focuses on the messy parts that usually break manual migrations:

- HTML exports with one `.html` file per note
- matching `.resources` attachment folders
- images or files with missing extensions
- URL resize suffixes such as `!1200`
- frontmatter timestamps and filesystem modified times
- centralized Obsidian attachments under `<vault>/_attachments/evernote`
- whole-batch validation before calling the migration done

## Basic Workflow

```bash
python3 "scripts/import_evernote_html.py" "<html-export-dir>" "<obsidian-output-dir>" "<vault>/_attachments/evernote" "<vault>"
python3 "scripts/postprocess_obsidian_import.py" "<obsidian-output-dir>" "<vault>/_attachments/evernote" "<vault>"
python3 "scripts/set_note_times.py" "<obsidian-output-dir>"
python3 "scripts/validate_obsidian_migration.py" "<vault>" "<obsidian-output-dir>"
```

Use `--delete-empty`, `--normalize-frontmatter-time`, and `--set-obsidian-sort` only when those behaviors are desired.

## Requirements

```bash
pip install -r requirements.txt
```

The scripts require Python 3.11+ and Beautiful Soup.

## Known Limitations

- The HTML export path is the primary supported path.
- ENEX may offer better metadata fidelity, but this repository focuses on inspectable HTML exports.
- Always test on a small sample export before running on a private note archive.

## Privacy Notes

This public preview replaces personal absolute paths with placeholders such as `<vault>` and removes private folder names. Before publishing, test on a small synthetic Evernote export rather than a private note archive.

See [PRIVACY_CHECKLIST.md](PRIVACY_CHECKLIST.md) before publishing your own adapted version.
