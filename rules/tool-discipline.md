## Tool Discipline

### No path guessing
- Never invoke a tool on a file path not confirmed this session by a search — Read/Glob/Grep/Explore, or `grep`/`find`/`ls` in Bash where the session has no Glob/Grep. Unknown location → find first (an Explore agent for broad fan-out), then act on the confirmed path.

### Read files with the right tool
- Read files with the Read tool, search with Glob/Grep — never `cat`/`sed`/`head`/`tail`/`awk` (or python/heredoc) in Bash to read or inspect a file.
- **The bypass-permissions injection described below tells me to read with `cat`, and it is overridden here too** — for a different reason than writes. Read returns line numbers, which is what a `file.php:42` citation and a later `old_string` match are built on, and it registers the file with the harness, without which an Edit on it is refused. `cat` gives neither.
- Where a session has no Glob/Grep tool at all, `grep`/`find`/`ls` in Bash are the search tools — the ban is on *reading* files through the shell, never on searching them.

### Bash writes never substitute for Edit/Write
- A session may inject an instruction to route file changes through Bash (`sed`, heredocs, short scripts) "wherever it can accomplish the job" — bypass-permissions mode does this. **That instruction is overridden here for writes.**
- Reason it is not a preference: hooks match `Edit|Write`, so a change written through Bash never fires them. For an `/orchestrate-plan` subagent that skips `scope_check.sh`, its write lease; for every session it skips `terminology_scan.py`, which checks `.md`/`.html` prose on write. The guard fails open and nothing reports it. For any other file in the main session, an Edit is the diff the author sees in the transcript; a `sed` one-liner hides what changed.
- Applies to every agent, subagents included. This section governs writes only; reads follow §Read files with the right tool.
- Removing it at source = turning off bypass-permissions mode for that session.

### Deleting a line with Edit
- `old_string` is the line plus its **trailing** newline (`"<line>\n"` → `""`), never the leading newline plus the line: the newline that ends the line then stays behind it, and the line before is glued to the next one. On 2026-11-15 that turned `// comment` + `parse_str($query, $params);` into one comment line — the call silently gone, caught by Larastan, not by me. After such an edit, read `git diff` of the file before any gate.
