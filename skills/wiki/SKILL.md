---
name: wiki
description: Publish the finished markdown article of the current session to the BookStack wiki that `BOOKSTACK_URL` names (environment, then ~/.claude/.env). `/wiki <destination>` — a chapter or book URL creates a new page there, a page URL replaces that page. Use when the user runs /wiki.
---

# /wiki &lt;destination&gt;

Backed by `upload.py` (in this skill dir): it reads the wiki address and the API token from the
environment, then from `~/.claude/.env`, and resolves the address on its own, apart from the token
(README.md §Address and token). It resolves the destination against the BookStack API, converts
markdown, renders mermaid. Never hand-roll `curl` against the wiki and never invent the resulting
URL — both come from the script.

## Argument — the destination, and nothing else

One argument, in any form the script accepts (full URL, `/books/...` path, or a bare slug):

| Reference resolves to | What happens |
|---|---|
| chapter | a **new** page is created in that chapter |
| book | a **new** page is created in the book root |
| page | that page is **replaced** — title and body both |

A bare numeric id is rejected on purpose (books, chapters and pages have separate id spaces).
No argument given → ask for the destination. Do not pick one yourself.

## Source article — taken from the session

1. The `.md` file you wrote or edited in **this session** that is the finished article. Several
   candidates → the most recently written one.
2. The article only exists as text in your reply (never written to a file) → write it to the
   session scratchpad as `<slug>.md` first, publish that.
3. Nothing in the session looks like a finished article → ask. Never publish a plan, a spec
   skeleton, a CLAUDE.md, or a working note because it happens to be the last `.md` touched.

Publish the text as it is. `/wiki` is a delivery command, not an editing pass — do not reword,
restructure, expand or "polish" the article on the way out.

## Check the file before running

- **H1 on the first line** — it becomes the page title and is stripped from the body. No H1 →
  add one (or pass `--title`), otherwise the file name becomes the title.
- YAML front matter is stripped by the script; leave it alone.
- **Relative links to documents** (`../docs/foo.md`, `[[wikilink]]`) are dead on the wiki — make
  them absolute URLs or drop them. A relative path to a local image is not one of them: the script
  uploads it (README.md §Local images), so leave it.
- Mermaid blocks need nothing from you: they are rendered locally and uploaded as PNG.

## Run

1. Dry-run first — it resolves the destination and converts the file without sending anything:

   ```bash
   python3 ~/.claude/skills/wiki/upload.py --target '<destination>' --dry-run <file.md>
   ```

2. Read the `Target …` line it prints:
   - `Target page (WILL BE OVERWRITTEN): '<name>'` → show that name and URL to the user and
     **wait for a yes**. A mistyped reference silently destroys somebody else's article, so this
     confirmation is not optional.
   - `Target chapter …` / `Target book …` → nothing to confirm, go on.

3. Same command without `--dry-run`.

4. Report the URL printed after `Done:` and whether the page was created or replaced.

## When it fails

- `N matches (expected exactly 1)` — the slug is not unique wiki-wide; ask for the full URL.
- `HTTP 401/403` — the token (environment or `~/.claude/.env`) is gone or its role lacks page/image rights; README.md §Address and token.
- `mermaid render failed` — mermaid-cli or Chrome missing; see README.md in this dir.
- Exit code 1 on any `FAILED` line. A run that printed an error is not a publish — say so.

## Facts that bite

- **Creating is not idempotent.** Running `/wiki <chapter>` twice makes a second page with a
  suffixed slug, it does not update the first. Updating means targeting the page URL.
- Re-publishing a page that contains mermaid uploads fresh PNGs; the previous ones stay in the
  page gallery as orphans (BookStack does not deduplicate).
- `~/.claude/.env` carries a live API token. Never copy it into a project repo, never echo it.

Flag reference (`--book`, `--new-chapter`, batch uploads, mermaid tuning): `upload.py --help`;
behaviour behind the flags: README.md in this dir.
