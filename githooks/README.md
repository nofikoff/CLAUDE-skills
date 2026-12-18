# githooks: leak scanner and git hooks of ~/.claude

The hooks keep denylisted names and real key values out of the commits made by `git commit` and `git merge` in this repository: `leakscan.py` matches the private denylist and the key values, gitleaks matches secret shapes. Python 3.9, stdlib only ([ADR-012](../docs/adr/adr-012-skill-scripts-run-on-system-python-3-9.md)). A matched value is never printed: not to stdout, not to stderr, not into a report. §Limits lists what the hooks do not see.

## Wiring

- `git config core.hooksPath githooks` in `~/.claude`, plus `brew install gitleaks`.
- `hooks/harness_selftest.py` adds `core.hooksPath не githooks` to its `FAILED` line when the value differs or one of `pre-commit`, `pre-merge-commit`, `commit-msg`, `pre-push` is not executable, `битая ссылка приватной части: <path>` when a link into `private/` leads to no file, `нет private/denylist.tsv` when `private/` or one of its links exists without the list (a missing list skips the denylist check with exit 0), and `gitleaks не найден` when it is not on `PATH`.
- `--no-verify` is neither documented nor allowed (`/commit`). A false match is fixed in the denylist.

## Hooks

```text
pre-commit:        leakscan.py staged  &&  gitleaks git --pre-commit --staged --redact --no-banner .
pre-merge-commit:  pre-commit
commit-msg:        leakscan.py message "$1"  &&  leakscan.py body "$1" | gitleaks stdin --redact --no-banner
pre-push:          leakscan.py prepush "$1" "$2"
```

- `pre-merge-commit` runs when the merge result is already staged and `HEAD` is still the first parent, so `staged` reads exactly what the merge brings in. A refused merge stays in progress (`MERGE_HEAD`): `git merge --abort` drops it, and the `git commit` that would finish it runs pre-commit on the same index.
- No `gitleaks` on `PATH`: pre-commit, pre-merge-commit and commit-msg refuse with `gitleaks not installed: brew install gitleaks`. There is no fallback lookup, so a GUI git client without Homebrew on its `PATH` is refused too.
- `.gitleaks.toml` at the root extends the default rules with allowlists by path only; a value pattern would also silence a real key of the same shape.

## Limits

- Git runs `pre-commit` for `git commit`, `pre-merge-commit` for a `git merge` or `git pull` that commits without a conflict, and `commit-msg` for both. A merge stopped by a conflict, `--no-commit` or `--squash` is finished by `git commit`, so pre-commit checks it.
- A fast-forward `git merge` or `git pull` creates no commit and runs no hook: the branch moves onto commits made in another clone, checked only if that clone runs these hooks. `cherry-pick`, `revert`, `rebase`, `am` and `commit-tree` create commits without any of these hooks, and `pre-push` looks for a commit without parent, not for content.
- So content from the archive history (`refs/remotes/archive/*`) reaches `main` only as `git checkout archive/<ref> -- <path>` followed by `git commit`: that commit goes through both hooks. A cherry-pick or rebase of archive commits is never used: their lines would reach the public remote unscanned. A merge is never used either: pre-merge-commit checks its result, but the archive commits come along as its second parent with their messages, authors and every earlier version of each line, and `pre-push` refuses their root commit.
- Git decides what is binary by `.gitattributes` too: it prints a text file marked `-diff` or `binary` as `Binary files differ`. leakscan reads the added lines of such a file anyway (`--text`, §Matching rules); gitleaks reads the same `git diff` and may skip the file, so a secret shape in it goes unseen.
- A linked worktree checks out tracked files only, so it has no `private/` and no `.env` of its own, and git runs its hooks there with the worktree's root as the current directory. leakscan reads the denylist and the key files at the main work tree, the parent of `git rev-parse --git-common-dir` when that ends in `/.git`. A main work tree without `private/denylist.tsv`, or one that cannot be found (a bare or `--separate-git-dir` main, where `--denylist` and `--secrets` or their variables are required), exits 2 instead of skipping; `--denylist` or `$LEAKSCAN_DENYLIST` stays the way to name a list explicitly.
- `pre-push` asks the receiving remote for its refs (`git ls-remote`): a second connection, and a push to an unreachable remote stops with exit 2. A push that only deletes refs asks nothing.

## CLI

```text
leakscan.py staged                 # index against HEAD: added lines + paths of A/R/C entries
leakscan.py message <file>         # commit message above the scissors line, '#'-led lines included
leakscan.py body <file>            # prints that same message, for gitleaks: no denylist, no summary line
leakscan.py tree <dir>             # every tracked file of <dir> and its path
leakscan.py history <dir>          # messages, author and committer names and addresses of every commit of <dir>
leakscan.py prepush <remote> [<url>]  # pre-push stdin: refuses a push that carries a root commit the remote lacks
  --denylist <path>                # default $LEAKSCAN_DENYLIST, else <main work tree>/private/denylist.tsv
  --secrets <path>...              # default $LEAKSCAN_SECRETS (':'-separated), else <main work tree>/.env and root key files
```

`<main work tree>` is the work tree of the caller's directory, not `<dir>`: `tree` of a clone, run from `~/.claude`, scans with the private list. In a linked worktree (`git worktree add`) it is the main work tree, the parent of the common git directory (§Limits). Root key files are the owner-only (mode 600) dotfiles at its top; in a JSON key file only fields named like a credential count.

`staged`, `message`, `tree` and `history` also match lines against the real key values from `--secrets`, by exact substring; `tree` and `history` take them from the caller's main work tree, like the denylist. Such a match has class `secret` and the key or file name as its alias, printed with its denylist matches replaced by `<alias>` (the alias comes from the data, not from the list). Not checked:

- values shorter than 12 characters, so ordinary words do not match;
- PEM armour lines (`-----BEGIN …`);
- a value with `://` under a key named like an address (`URL`, `URI`, `HOST`, `ENDPOINT`, `ADDR`): public text that code quotes. A URL under any other key (a webhook, a DSN with a password) is checked whole, and only whole: its password or path alone is not.

An env file is read line by line, as `lib/claude_env.py` reads it: a line with `=` gives the part after the first `=` under the part before it, whatever the key's spelling (`my-key=value` is a pair). A key that is not a plain identifier may be a token that ends in `=` (base64 padding), so such a line is a raw token as well. Any other non-comment line is a raw token under the file name.

| Exit | Meaning |
|---|---|
| 0 | no match, or `staged` / `message` with no denylist (one line `leakscan: no denylist, skipped` on stderr) |
| 1 | matches found |
| 2 | error: a broken denylist line, `<dir>` is not a git repository, an unreadable file, an exception the scanner did not foresee (printed as `internal error: <type>`, never its text); `tree` or `history` without a denylist (`--denylist` or `$LEAKSCAN_DENYLIST` names it); `staged` or `message` in a linked worktree whose main work tree has no denylist (§Limits); `prepush` with a `LEAKSCAN_ALLOW_ROOT` that names no commit |

`tree` and `history` are the checks before publication, so a missing denylist is an error there: a run from a directory without `private/` (a fresh clone, `/tmp`) must not look like a clean pass. A plain work tree without a list, the public clone, keeps the skip for `staged` and `message`: key values are still checked.

## Output

```text
<path>:<line>: <class> → <alias>
<path>: path: <class> → <alias>                 # a match in the file path
commit <sha7>: message:<line>: <class> → <alias>
commit <sha7>: author|committer: <class> → <alias>
```

Every denylist match inside a printed path, key or file name, or ref name is replaced by `<alias>`. Matches are taken on the original text and merged where they overlap, so an entry inside a longer one leaves no tail of the longer one (`acme` and `acme-billing` on `acme-billing.md` print one `<alias>`, that of the longer entry). `prepush` prints the remote without the userinfo of a URL (`https://user:token@host/…` → `https://host/…`). `tree` and `history` always end with `leakscan: <N> matches in <M> places`; the other modes print it only after a match. `history` also prints `leakscan: identities <K>`, the number of distinct (name, address) pairs; the public history expects 1.

## Denylist: `private/denylist.tsv`

Tracked by the private repository only.

```text
# regex<TAB>alias<TAB>class          ← '#'-led and empty lines are skipped
<regex>	<alias>	<class>
```

- `regex`: Python `re`, applied as is to every line; the list sets its own boundaries. A Latin name is written as `(?<![A-Za-z0-9])…(?![A-Za-z0-9])`, so `_` is a boundary and `name_table` matches. A Cyrillic name is written as its stem without a right boundary, so oblique cases match. The case flag goes inside: `(?i)`.
- `alias`: what the hook prints instead of the match: an alias (`work-backend`), a synthetic example, or `<class>` when the string has to go.
- `class`: one of `personal`, `employer`, `infra`, `third-party`. There is no `secret` class: key values are read from `.env` and the key files, so no second copy of a secret exists.
- A line with a wrong field count, an unknown class, or a regex that does not compile or matches the empty string exits 2; the other lines still scan.

## Matching rules

- `staged` reads `git diff --cached --text -U0 --no-color --no-ext-diff --no-textconv -M` over the paths that are not binary, takes the `+` lines except `+++`, and the line number from the hunk header. Paths are the new names of `A`, `R` and `C` entries; a rename passes both its names, so only the lines it changes are read. The paths go as literal pathspecs in argument lists of up to 50000 bytes, a rename never split. `--text` keeps `.gitattributes` (`-diff`, `binary`) from hiding the lines of a text file.
- `message` checks `#`-led lines too: `git commit -m` and `-F` keep them in the message, and in editor mode git strips them only after the hook. The tail below the scissors line `# ------------------------ >8 ------------------------` is the `commit -v` diff that pre-commit has already checked; neither `message` nor gitleaks reads it (`body` prints what is left, so the rule lives in one place). It is a tail only when git's own `#` lines and then `diff --git` follow the scissors line: a scissors line typed into `-m` hides nothing below it, because git keeps it in the message. A scissors line that ends in CRLF is no tail either: git cuts at the LF-terminated line only, so after an editor that writes CRLF the diff, removed lines included, is committed as message text and is read as such.
- A binary file gets the path check only. `staged` and `tree` print it as `<path>: binary`, not counted as a match; a reviewer looks at it. Binary means a NUL byte in the first 8000 bytes of the blob, in both modes; `.gitattributes` does not decide it (§Limits for gitleaks). `staged` reads only those 8000 bytes of a blob and keeps a binary path out of the patch, so a large binary file is never loaded into memory.
- `tree` reads tracked files only, so the symlinks into `private/` are never read.
- `staged` refuses a path inside `private/` and a symlink (mode `120000`) whose target leads into `private/` or outside the repository. `tree` prints such paths as matches of class `private`.
- `prepush` reads `<local ref> <local sha> <remote ref> <remote sha>` lines, split from the right: git passes the source as typed, so `<local ref>` can be `main@{1 week ago}` with spaces. A line that does not parse (a missing field, an object name that is not hex) exits 2, so the push stops. For the remote `archive` it exits 0. For any other remote it lists `git rev-list --max-parents=0 <local sha>` minus everything reachable from the commits and tags that `git ls-remote <url>` advertises and this clone holds (plus the remote sha of the ref), and refuses the push if a commit without parent is among them: the public history has one root commit ([ADR-064](../docs/adr/adr-064-public-release-from-one-root-commit-history-in-private-archive.md)). `<url>` is the hook's second argument, the address git pushes to (`remote.<name>.pushurl` included). The remote's own answer is what counts: `refs/remotes/<remote>/*` of the clone is not read, because it keeps naming an old history after `git remote set-url` or a fetch without `--prune`. A remote that cannot be listed exits 2. The sha in `LEAKSCAN_ALLOW_ROOT` passes; it is set only for the push that publishes that root. A value that names no commit (a typo, the sha of another clone) exits 2 with `leakscan: LEAKSCAN_ALLOW_ROOT does not name a commit`.
- `staged` on a commit of up to 50 files finishes within 5 s on the author's machine; slower is a defect.

## Tests

`githooks/tests/test_leakscan.py` covers the scanner in temporary repositories, `githooks/tests/test_hooks.py` the hooks through real git and `core.hooksPath`, a merge from a second clone, a linked worktree, each command §Limits lists as unhooked (and that an ordinary `git commit` in the same repository is refused, so the hooks are wired), the sentence of `CLAUDE.md` about them, and the publication order (push to the archive, the root by URL, `origin` renamed to `archive`) included. Values are synthetic; a key of a gitleaks shape is assembled at run time. Both files run on `python3` and on `/usr/bin/python3` (3.9).
