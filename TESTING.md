# Testing

Run a syntax check:

```bash
python3 -m py_compile scripts/*.py
```

Run the workflow on a small synthetic export:

```bash
python3 scripts/import_evernote_html.py examples/sample-export "output/vault/Evernote Import" output/vault/_attachments/evernote output/vault
python3 scripts/postprocess_obsidian_import.py "output/vault/Evernote Import" output/vault/_attachments/evernote output/vault
python3 scripts/set_note_times.py "output/vault/Evernote Import" --timezone local
python3 scripts/validate_obsidian_migration.py output/vault "Evernote Import" --normalize-frontmatter-time --timezone local
```

Expected final validation includes:

```text
md_files 1
attachment_links 2
problems 0
```

Do not test with private notes inside the repository.
