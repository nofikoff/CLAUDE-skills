# BookStack Wiki Uploader

Uploads markdown files to a BookStack wiki over the REST API (`/api`, token `id:secret`).
` ```mermaid ` blocks are rendered to PNG and uploaded as images — BookStack does not understand mermaid.

Engine of the `/wiki` skill: how the agent uses it is in `SKILL.md`; flags and examples are in
`python3 upload.py --help`. This file holds what neither of those says.

## Dependencies

```bash
# the interpreter that runs upload.py needs `markdown`; the system Python 3.9 (ADR-012), whose pip 21
# has no --break-system-packages:
/usr/bin/python3 -m pip install --user markdown
# a Homebrew python3 refuses a bare install (PEP 668):
python3 -m pip install --user --break-system-packages markdown
# mermaid-cli without a bundled Chrome — the system one is used
PUPPETEER_SKIP_DOWNLOAD=true npm install --prefix ~/.claude/vendor/wiki-tools
```

`mmdc` lands in `~/.claude/vendor/wiki-tools/node_modules/.bin/` — outside the skills tree, because
415 MB of dependencies under `skills/` slows every scan and backup of it. Chrome is located in the
order `PUPPETEER_EXECUTABLE_PATH` → `/Applications/Google Chrome.app` → puppeteer cache; override
with `--mmdc PATH` / `--chrome PATH`. Files without mermaid blocks never touch the toolchain.

## Address and token

Token resolution order: `--token-id/--token-secret` → env `BOOKSTACK_TOKEN_ID`/`BOOKSTACK_TOKEN_SECRET`
→ `--env-file` (default `~/.claude/.env`, untracked; `lib/claude_env.py`, keys in `.env.example`).
The address `BOOKSTACK_URL` comes from env, then the same `--env-file`. It is resolved on its own, not
bound to where the token came from: a `BOOKSTACK_URL` exported in the shell wins over the file even
when the token is read from the file or passed as flags, and the token then goes to that address.
`/wiki` passes no flags, so both follow one order, env then `~/.claude/.env`. There is no default
address: without the key the first request stops and names it. The address must start with `https://`
(`http://` only for `localhost` or `127.0.0.1`), because the token travels with every request; any other
value, a bare host name included, stops the first request the same way.

New token: the wiki → avatar → Edit Profile → **Access & Security** → API Tokens → Create Token.
It does not expire but inherits its owner's role: without rights to create pages/chapters
and upload images the API answers 403.

## References

`--target` infers the kind: `/chapter/` creates a page in the chapter, `/page/` overwrites the
page, `/books/<slug>` puts it in the book root. A bare slug is looked up across books, chapters
and pages at once and accepted only when exactly one entity owns it — otherwise the script fails
with `N matches (expected exactly 1)` rather than guessing. A bare numeric id is rejected by
`--target`: book, chapter and page ids are independent, `659` exists in all three.

## Chapters (`--new-chapter`)

An existing chapter is matched by **name** (case-insensitive), not by slug: BookStack
transliterates cyrillic, so a locally guessed slug for a russian title would never match. Page
order in the chapter = file order on the command line. Under `--dry-run` a missing chapter is
reported, not created.

**Creating pages is not idempotent.** Every run without `--update` creates **new** pages even when
one with that title exists (BookStack suffixes the slug). Updating an uploaded article is
`--update <page_ref>`, one file at a time.

## Mermaid → images

All diagrams of a file are rendered locally first (`mmdc` + system Chrome), before anything is
sent — a render failure leaves the wiki untouched, and `--dry-run` renders too. Then each PNG goes
to the target page's gallery (`POST /api/image-gallery`, `type=gallery`, `uploaded_to=<page_id>`)
and the block is replaced by an `<img>` with the full-size URL.

`uploaded_to` needs an existing page, so a new file with diagrams takes two requests:
`POST /api/pages` with placeholders still in the body, then `PUT /api/pages/{id}` with the final
HTML. If an upload fails between the two, the error names the created page so it can be fixed with
`--update` instead of re-created.

A repeated `--update` uploads the images again (BookStack does not deduplicate); the old PNGs stay
in the page gallery as orphans — clean up via the image manager or `DELETE /api/image-gallery/{id}`.
On a name collision BookStack prefixes the image name with random characters
(`NIediagram-0.png`); display is unaffected.

## Local images

A relative `src`/`href` in the converted HTML that resolves, against the markdown file's
directory, to an existing `.png/.jpg/.jpeg/.gif/.webp` is uploaded to the same gallery and both
attributes are rewritten to the gallery URL — so `[![alt](img/x.jpg)](img/x.jpg)` keeps its
click-to-full-size link. Absolute paths, URLs and anchors are left alone. Same two-request flow
and the same orphan behaviour on `--update` as diagrams.

## Page title

The first `# H1` outside fenced code; it is removed from the body (BookStack shows the title
separately). No H1 → the file name. `--title` overrides. Leading YAML front matter is stripped
before conversion — BookStack would print it as text.
