# Privacy Checklist

Before publishing an adapted version of this repository, check that it does not include:

- real Evernote or Yinxiang Biji exports
- private note text, PDFs, images, or attachments
- real Obsidian vault paths
- account IDs, emails, tokens, or API keys
- personal folder names or project names that should stay private
- generated migration reports from private archives

Recommended scan:

```bash
rg -n "token|secret|password|api[_-]?key|/Users/|iCloud|Mobile Documents|wechat|weixin|slack|discord|telegram" .
```

Use synthetic examples only.
