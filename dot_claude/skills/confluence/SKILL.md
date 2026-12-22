---
name: confluence
description: Search Confluence and read pages as Markdown with the read-only cfl CLI. Use when the user mentions Confluence, a wiki page, an atlassian.net/wiki URL or /wiki/x/ tiny link, or asks to find, read, summarize or export internal documentation.
allowed-tools: Bash(cfl *)
---

# Confluence via cfl

`cfl` is a read-only Confluence Cloud CLI. It can search, fetch pages as Markdown and list attachments. It can't create or edit anything. The site, email and token are in `~/.config/cfl/config.toml`, which chezmoi writes from 1Password.

If a command says cfl isn't set up or the credentials were rejected, tell the user: the token in 1Password may need rotating, then `chezmoi apply` rewrites the config. Don't run `cfl auth login` or `cfl auth logout`; they rewrite the managed file. Never ask for the token, and never read the config file, which holds it.

## Search

```bash
cfl search deployment runbook                 # full text, pages + blog posts
cfl search --title "release checklist" --space OPS --limit 5
cfl search --cql 'label = "onboarding" and lastmodified > now("-30d")' --json
```

- `--json` returns `{results: [{id, type, title, space, spaceKey, url, modified, lastModified, excerpt}], total, cql}`.
- `--space` and `--type` can be repeated or comma-separated.
- `--cql` is ANDed with any text, title, space or type filters.
- `--show-cql` prints the generated query to stderr.

## Read a page

```bash
cfl page get <id | page URL | /wiki/x/… tiny link>            # front matter + Markdown
cfl page get <ref> --body-only                                 # Markdown only
cfl page get <ref> --format json                               # metadata + "markdown"
cfl page get <ref> -o notes/page.md --images notes/page-img    # save, with images
cfl page get <ref> --format storage                            # raw storage XML (macro details)
cfl page attachments <ref> --json
```

The front matter includes title, space, url, breadcrumbs, version and the last updated/updated_by. Use them when the user asks how current a page is.

Long pages can be large, so save them with `-o` and read the file in sections instead of printing them to the terminal.

`--images` needs a token with the attachment scope. Without it, cfl warns and keeps the image URLs, and you can carry on.

Use `cfl auth status` to check the setup.
