---
name: inbox-outbox
description: The project inbox/outbox workflow with the ledger CLI. Use when working from files in a repo's inbox/ (emails, meeting transcripts, Confluence pages), when drafting something to send (an email reply, later issues or pages) into outbox/, when writing a meeting note or other site page from inbox material, or when asked where something came from or what came out of it.
allowed-tools: Bash(ledger *)
---

# Inbox / outbox

The full conventions (reference schemes, the outbox schema, ledger
events) are printed by `ledger workflow`; read it when you need a detail
this page doesn't cover. In short:

- `inbox/`: raw inputs. Read them; **never edit them**.
- Generated work goes to the project's docs site (a Hugo `content/` page) or
  to `outbox/` as a draft. Nothing else is generated.
- `.ledger.jsonl` records which inputs led to which outputs. Write it only
  through `ledger`, never by hand.

All of this lives in the **main checkout**, shared by every worktree.
`ledger root` prints it. Site pages are in the checkout you're working in.

## Every output gets a generated event

List every input you used, including every inbox file the work came
from: an answers file, a list of questions, a pasted thread. An inbox file
that no output cites never gets processed. An input is a path or a
reference:

- an inbox file path: `ledger` hashes it and records it the first time;
- `message-id:<...>` for an email whose Message-ID you know, which still
  works after the inbox copy is gone (read it from the `.eml` headers);
- `confluence:<page id>@v<version>` for a Confluence page (from the front
  matter `cfl page get` writes);
- `jira:KEY-123`, `url:https://...`, a site page path or `site:...`, or
  `outbox:<id>`.

### A site page (meeting note, design doc)

Write the page, then record it:

```bash
ledger generated content/meetings/2026-12-22/index.md \
  --input "$(ledger root)/inbox/2026-12-22-standup.vtt"
```

- **No lineage in the page's front matter**: no `derived_from` or `agent`,
  and no inbox filenames or Message-IDs anywhere. The site publishes front
  matter. A hook rejects lineage fields in `content/` pages.
- **Give action items IDs**: `(owner: Alice, due: 2026-12-23, id: a1)`,
  numbered `a1`, `a2`, ... within the page, so outbox items can point to
  `site:meetings/2026-12-22#ai-a1`.

### An outbox item (an email)

```bash
ledger new email reply-alice-rollout \
  --input content/meetings/2026-12-22/index.md#ai-a3 \
  --input "message-id:<CAF123@mail.example.com>" \
  --to alice@example.com --subject "Re: Rollout timeline" \
  --in-reply-to "<CAF123@mail.example.com>"
```

It prints the new file's path (`outbox/YYYY-MM-DD-<slug>.md`, status
`draft`). Then edit that file: write the body under the front matter and
fill in or fix `email.to`, `cc` and `subject`. Don't create outbox files
any other way. A hook runs `ledger check` on every outbox file you write
and shows you what to fix.

The body is the email text in Markdown, ready to send. Use no
placeholders; if you're missing a fact, ask the user, or leave a clearly
marked TODO and say so.

### An outbox item (a command to run)

For changes a tool makes to another system (a changeset for a CLI to
apply), draft a `shell` item; the user approves and runs it:

```bash
ledger new shell apply-cleanup-batch-1 \
  --input jira:PROJ-123 \
  --command "mytool apply --write -" --check "mytool apply -"
```

Write the body: a short note for the reviewer, then **one** fenced code
block, which is the command's stdin. Run the dry run yourself with
`ledger run --check <id>` and fix what it reports. When it's done, tell
the user they can approve it with `ledger ready <id>` and run it with
`ledger run <id>`. The run records the output in the item. Never run it
yourself: a hook blocks `ledger run` without `--check`.

## What you never do

- **`ledger ready`**: approval is the user's. When a draft is done, tell
  the user its path and that they can approve it with `ledger ready <id>`.
  A hook blocks the command anyway.
- **`ledger run <id>`**: running a shell item is the user's too. Only
  `ledger run --check <id>` is yours.
- **Mark something sent or failed** (`ledger sent` / `ledger failed`)
  unless the user tells you it was sent, or asks you to record it.
- **Edit or delete inbox files.** Adding a new file to `inbox/` (saving an
  email the user pasted, `cfl page get -o inbox/...`) is fine.

## Finishing with an input

When everything an inbox file called for is done (published, or drafted in
the outbox), move it to `inbox/processed/`:

```bash
ledger process "$(ledger root)/inbox/2026-12-22-standup.vtt"
```

Ask first if it's not clear whether anything is left to do.

Outbox items finish later, when the user sends or runs them. When the user
says an item was sent, or you read the result of a `ledger run`, process
the inputs it finished: `ledger trace <item>` shows them. A failed item
isn't finished until its retry is sent.

`ledger check` warns about inbox files left behind: ones nothing came from
(cite them, or ask whether to delete them), and ones whose work is all done
(process them). Run it when you finish a piece of work.

## Where did this come from?

```bash
ledger trace outbox/2026-12-22-reply-alice-rollout.md   # or any path or reference
ledger check                                            # validate the outbox and the ledger
```

`trace` shows the item's history, what it came from (down to the inbox
files) and what came from it. Each event names the agent session that
recorded it; `claude --resume <session>` reopens that conversation.
