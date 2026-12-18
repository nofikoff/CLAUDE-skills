#!/usr/bin/env python3
"""docs-doctor — mechanical documentation checks for /docs-for-agents.

Run from the repo root. Documents scanned: docs/**/*.md outside docs/_*/,
specs/**/*.md (Spec Kit packages and specs/RETIRED.md), CLAUDE.md, AGENTS.md.
Fixes nothing, only prints findings:

  1. broken relative links between those documents; `/x` resolves against the
     repo root, as GitLab renders it;
  2. code paths named in documents that do not exist on disk;
  3. references to docs/*.md from code that point at nothing (the second
     discoverability channel);
  4. docs/specs/ files missing from the CLAUDE.md pointer map (unreachable).
     The map is the CLAUDE.md section with its @imports expanded, plus the
     bodies of .claude/rules/**/*.md when that directory exists;
  5. commands named in CLAUDE.md (imports expanded, rules included) that the
     project manifest does not define;
  6. references to a superseded or deprecated ADR that do not say so. Silent
     on a `(partial)` supersession (the rest of the ADR stays in force), on the
     ADR that revokes it (`Supersedes:` in its own header), on a line that also
     names a successor, and on a line that itself says the ADR is superseded /
     deprecated;
  7. docs/techdebt/ files off the canonical header (a status field — the canon
     has none; missing Next actor / Filed / Source in the header of a per-item file; missing
     Closes when / Affects, or a `Closes when` line techdebt_header.py or an
     `Affects` line adr_affects.py rejects, in the header of a per-item file
     and of every `###` item under `## Open` of a per-context log — the three
     per-item fields are not asked of a log, nor anything of an item under
     `## Closed`);
  8. ADRs off the canonical header contract (a Status field, a `## Status`
     section, a status header — none belong in an ADR: a merged one is accepted
     by definition, revocation is the Supersedes / Superseded by pair). The
     output is the list of files whose header needs migration;
  9. `Affects` lines that do not parse, and globs that match no tracked file —
     adr_affects.py lint. Needs Python 3.13+ and a git checkout; skipped
     with a note otherwise.

`--all` adds to section 2 the findings hidden as weak (a bare filename) or as
declared: a path named as the old address on a `> Correction YYYY-MM-DD:`
line — the canonical marker that frozen ADR text has moved on (legacy
`> **History:**` and `> Pointer` lines are read the same way) — and a target:
a path inside an Action / Definition of Done block, or anywhere in a plan
(docs/plans/) or a Spec Kit package (specs/), which describe what is to be
built rather than assert it exists.

The script finds facts. Document class, duplicates and stale wording are
reading, not something a machine checks.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adr_affects  # noqa: E402 — the one ADR header parser, sibling file
import techdebt_header  # noqa: E402 — the one debt header reader, sibling file

SKIP_DIRS = {
    '.git', 'node_modules', 'vendor', 'dist', 'build', 'out', 'target',
    '.next', '.nuxt', '.output', 'coverage', '__pycache__', '.venv', 'venv',
    '.idea', '.vscode', '.gradle', 'Pods', '.terraform', '.pytest_cache',
}
CODE_EXT = {
    '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.vue', '.svelte', '.astro',
    '.py', '.go', '.rb', '.php', '.java', '.kt', '.rs', '.swift', '.cs',
    '.scss', '.css', '.sql', '.sh',
}
DOC_EXT = {
    'ts', 'tsx', 'js', 'jsx', 'mjs', 'cjs', 'vue', 'svelte', 'astro', 'py',
    'go', 'rb', 'php', 'java', 'kt', 'rs', 'swift', 'cs', 'scss', 'css',
    'sql', 'sh', 'json', 'yaml', 'yml', 'toml',
}

# A path with a placeholder is a template, not a claim.
PLACEHOLDER = re.compile(r'[<>{}*$…]|\.\.\.|\bNNN\b|YYYY')
# Target is either <angle-bracketed> or a run without whitespace; an optional
# "title" / 'title' / (title) follows it.
MD_LINK = re.compile(
    r'\[[^\]]*\]\(\s*(?:<([^>]+)>|([^)\s]+))'
    r'(?:\s+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?\s*\)')
URL_SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:')
DOC_REF_IN_CODE = re.compile(r'docs/[A-Za-z0-9_./-]+\.md')
CODE_PATH = re.compile(r'`([A-Za-z0-9_@./-]+\.(?:' + '|'.join(sorted(DOC_EXT)) + r'))`')
PATH_TOKEN = re.compile(r'[A-Za-z0-9_./-]+')
RUN_CMD = re.compile(r'`(?:npm run|yarn|pnpm run|pnpm|make)\s+([A-Za-z0-9:_-]+)')
GENERATED = re.compile(r'/generated/|\.generated\.|/__generated__/')
HEADING = re.compile(r'^(#{1,6})\s+(.*)$')
SPEC_REF = re.compile(r'docs/specs/([A-Za-z0-9_./-]+\.md)')
# Claude Code's import grammar: `@path` after whitespace, `\ ` escapes a space,
# nothing inside a code span or a fenced block, at most four hops.
IMPORT = re.compile(r'(?<!\S)@((?:\\ |\S)+)')
CODE_SPAN = re.compile(r'(`+).*?\1')
FENCE = re.compile(r'^\s*(```|~~~)')
IMPORT_MAX_HOPS = 4
RULES_DIR = '.claude/rules'
# docs/specs/<genre>/<dir> — the genre directory itself prefixes every map line.
OWN_DIRECTORY_MIN_SLASHES = 3

# A line that DECLARES a pointer stale. A path named on it counts as historical
# for the rest of the document — otherwise "a merged ADR's text is not touched"
# and "a path must exist" contradict each other, and the check wins because it
# prints red. The regex keeps matching Russian-language corpora.
HISTORICAL_LINE = re.compile(
    r'^\s*>\s*Correction\b|\*\*History:\*\*|^\s*>\s*Pointers?\b|^\s*>\s*Указател',
    re.I | re.M)
# Block headings under which a path is a target, not a claim about today.
TARGET_HEADINGS = (
    'action', 'definition of done', 'follow-up', 'follow up', 'acceptance',
    'действие', 'что сделать', 'план', 'приёмка', 'приемка',
)
# Trees whose whole body is a target: plans and Spec Kit packages name the files
# they are about to create.
TARGET_TREES = ('docs/plans/', 'specs/')
ADR_REF = re.compile(r'\bADR[-\s]?(\d{1,4})\b|adr-(\d{1,4})-')
# A caveat that clears a section 6 finding: the citing line itself says the ADR is dead.
SUPERSEDED_EXCUSE = re.compile(
    r'supersed|deprecat|отмен|устарел|устаревш|заменён|заменен|историч|historical', re.I)


def walk(root, want_ext=None, skip_underscore_dirs=False):
    # Dot-dirs are skipped for listing only; existence checks use os.path.
    for base, dirs, files in os.walk(root):
        dirs[:] = [
            d for d in dirs
            if d not in SKIP_DIRS and not d.startswith('.')
            and not (skip_underscore_dirs and d.startswith('_'))
        ]
        for f in files:
            if want_ext is None or os.path.splitext(f)[1] in want_ext:
                yield os.path.relpath(os.path.join(base, f), '.')


def committed_docs():
    docs = []
    if os.path.isdir('docs'):
        docs += sorted(walk('docs', {'.md'}, skip_underscore_dirs=True))
    if os.path.isdir('specs'):
        docs += sorted(walk('specs', {'.md'}, skip_underscore_dirs=True))
    for extra in ('CLAUDE.md', 'AGENTS.md'):
        if os.path.isfile(extra):
            docs.append(extra)
    return docs


def read(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def line_of(text, pos):
    return text[:pos].count('\n') + 1


def path_tokens(text):
    """Whole path-like tokens, so `a.md` never matches inside `sub/a.md`."""
    out = set()
    for tok in PATH_TOKEN.findall(text):
        tok = tok.rstrip('.')
        out.add(tok[2:] if tok.startswith('./') else tok)
    return out


def code_path_exists(raw, doc, all_files):
    """(exists, repo-relative probe) for a backticked path cited in `doc`.

    `./x` and `../x` resolve against the citing file; `./x` also against the
    repo root, where docs conventionally mean it. Neither falls back to a
    suffix match: an explicit relative path names one file. A bare `a/b.ts`
    may be a tail of a longer path, so it also matches by suffix.
    """
    p = raw[1:] if raw.startswith('@') else raw  # `@/alias` or `@scope/pkg`
    doc_dir = os.path.dirname(doc)
    relative = p.startswith(('./', '../'))
    if relative:
        candidates = [os.path.normpath(os.path.join(doc_dir, p))]
        if p.startswith('./'):
            candidates.append(os.path.normpath(p[2:]))
    else:
        p = p.lstrip('/')
        candidates = [os.path.normpath(p), os.path.normpath(os.path.join(doc_dir, p))]
    for c in candidates:
        if not c.startswith('..') and os.path.exists(c):
            return True, c
    probe = candidates[0]
    if (not relative and not probe.startswith('..')
            and any(f.endswith('/' + probe) for f in all_files)):
        return True, probe
    return False, probe


def project_commands():
    """Command names the project can actually run."""
    names = set()
    if os.path.isfile('package.json'):
        try:
            names |= set(json.loads(read('package.json')).get('scripts', {}))
        except (json.JSONDecodeError, OSError):
            pass
    if os.path.isfile('Makefile'):
        try:
            for line in read('Makefile').split('\n'):
                m = re.match(r'^([A-Za-z0-9_.-]+)\s*:(?!=)', line)
                if m:
                    names.add(m.group(1))
        except OSError:
            pass
    return names


def import_targets(line, path):
    """Files a CLAUDE.md line imports, resolved against the importing file."""
    for m in IMPORT.finditer(CODE_SPAN.sub('', line)):
        raw = m.group(1).replace('\\ ', ' ')
        for cand in (raw, raw.rstrip('.,;:)')):
            p = os.path.expanduser(cand)
            if not os.path.isabs(p):
                p = os.path.join(os.path.dirname(path), p)
            if os.path.isfile(p):
                yield p
                break


def expand_imports(path, hops=0, seen=frozenset()):
    """[(line, base, file, lineno)], @imports spliced in after their line.

    An imported file loads at launch like CLAUDE.md itself, so a map kept there
    is the map. `base` is the directory of the file the line came from, because
    a path in docs/CLAUDE.md is written from docs/.
    """
    seen = seen | {os.path.realpath(path)}
    src = os.path.relpath(path, '.')
    base = os.path.dirname(src)
    out, fenced = [], False
    for lineno, line in enumerate(read(path).split('\n'), 1):
        out.append((line, base, src, lineno))
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced or hops >= IMPORT_MAX_HOPS:
            continue
        for target in import_targets(line, path):
            if os.path.realpath(target) not in seen:
                out += expand_imports(target, hops + 1, seen)
    return out


def rule_files():
    """.claude/rules/**/*.md — Claude Code discovers rules recursively."""
    if not os.path.isdir(RULES_DIR):
        return []
    found = []
    for base, _dirs, files in os.walk(RULES_DIR):
        found += [os.path.join(base, f) for f in files if f.endswith('.md')]
    return sorted(found)


def rule_lines(path):
    """A rule's body without its frontmatter, read from docs/.

    A rule has no link base of its own; one cut out of docs/CLAUDE.md keeps
    that file's docs/-relative paths.
    """
    text = read(path)
    skipped = 0
    m = re.match(r'---\n.*?\n---[ \t]*(?:\n|$)', text, re.S)
    if m:
        skipped = text[:m.end()].count('\n')
        text = text[m.end():]
    return [(line, 'docs', path, skipped + n) for n, line in enumerate(text.split('\n'), 1)]


def tokens_of(lines):
    """Path tokens of expanded lines, each also read from its base directory."""
    out = set()
    for line, base, *_ in lines:
        for tok in path_tokens(line):
            out.add(tok)
            if base:
                p = os.path.normpath(os.path.join(base, tok))
                out.add(p + '/' if tok.endswith('/') else p)
    return out


def is_mapped(spec, tokens):
    """The spec's path, or a parent directory of it named as a path of its own
    (`dir/`) or through its README.md. The genre directory right under
    docs/specs/ never counts."""
    if {spec, os.path.relpath(spec, 'docs/specs')} & tokens:
        return True
    d = os.path.dirname(spec)
    while d.count('/') >= OWN_DIRECTORY_MIN_SLASHES:
        if {d + '/', d + '/README.md'} & tokens:
            return True
        d = os.path.dirname(d)
    return False


def sections_of(lines):
    """[(heading|None, [expanded line])] split at headings of any level."""
    out, head, body = [], None, []
    for item in lines:
        m = HEADING.match(item[0])
        if m:
            out.append((head, body))
            head, body = m.group(2).strip(), []
        else:
            body.append(item)
    out.append((head, body))
    return out


def claude_map_block(lines):
    """The CLAUDE.md section carrying the pointer map.

    Repos name the map differently and in different languages, so it is found
    by content: the section with the most distinct docs/specs/**.md links. A
    whole-file search would pass a spec mentioned in a stray paragraph but
    absent from the map, which then stays unreachable.
    """
    best, best_n = None, 0
    for head, body in sections_of(lines):
        refs = set()
        for line, base, *_ in body:
            refs.update(SPEC_REF.findall(line))
            if base:
                refs.update(t[len('docs/specs/'):] for t in tokens_of([(line, base)])
                            if t.startswith('docs/specs/') and t.endswith('.md'))
        if len(refs) > best_n:
            best, best_n = (head, body), len(refs)
    return best if best_n >= 2 else None


def adr_index():
    """number -> (path, label, reason it is dead | '', successors, header).

    Dead means fully superseded: at least one successor without `(partial)`, as
    the reference test's AdrRecord::state decides. A partial supersession leaves
    the rest of the ADR in force, so citing it is not a finding.

    Canon: revocation is a `**Superseded by:** ADR-NNN` line, no Status field.
    A legacy corpus still carries `**Status:** Superseded by ADR-NNN` — read
    that too, or the check stays silent exactly where the corpus is not
    migrated yet. The header grammar itself lives in adr_affects.py.
    """
    out = {}
    for rec in adr_affects.load_corpus('.'):
        items = rec.superseded_by
        heirs = {n.lstrip('0') or '0' for n, _ in items} if rec.has_superseded_by else rec.legacy_heirs
        full = [n for n, partial in items if not partial]
        if full:
            reason = 'superseded by ' + ', '.join(f'ADR-{n}' for n in full)
        elif rec.has_superseded_by:
            reason = ''
        elif adr_affects.DEAD_STATUS.search(rec.legacy_status):
            reason = rec.legacy_status
        else:
            reason = ''
        out[rec.key] = (rec.file, rec.id, reason, heirs, rec.head)
    return out


def supersedes_of(text):
    """ADR numbers the document itself revokes in its header."""
    return adr_affects.supersedes_numbers(text)


def computed_field_problems(path, entry):
    """Problems of `Closes when` and `Affects` in the header of one techdebt_header.Entry.

    /speckit-revision computes rows from both, reading the header only, so a line
    below it counts as missing. Both grammars are the ones it reads: `Closes when` is
    techdebt_header.py's, `Affects` is adr_affects.py's, `none` included. Its
    `stale-us` row reads `Next actor` and `Filed` the same way; techdebt_problems
    asks for those of a per-item file.
    """
    problems = []
    closes_lines = techdebt_header.labels(entry.lines, entry.first_line).get('Closes when')
    if not closes_lines:
        problems.append('missing `- **Closes when:**`')
    _closes, errors = techdebt_header.parse_closes(closes_lines or [])
    problems += [f'`Closes when` line {e["line"]}: {e["message"]}' for e in errors]
    _globs, line, errors = adr_affects.parse_header_affects(path, entry.lines, entry.first_line)
    if line is None:
        problems.append('missing `- **Affects:**`')
    problems += [f'`Affects` line {e["line"]}: {e["message"]}' for e in errors]
    return problems


def techdebt_problems(path):
    """Where one debt file departs from the canonical header.

    Canon: no status field at all (the file is here, so it is open); a
    per-item file requires Next actor / Filed / Source / Closes when / Affects
    in the header, the lines before its first `## `. A per-context living log (`## Open` /
    `## Closed`) asks only Closes when / Affects, of each `###` item under
    `## Open`. `Next actor` replaced `Owner`: whose turn it is, not who might do it.
    """
    text = read(path)
    lines = text.split('\n')
    problems = []
    for label, rx in (('**Status:**', r'\*\*Status:\*\*'),
                      ('**Updated:**', r'\*\*Updated:\*\*'),
                      ('**History:**', r'\*\*History:\*\*'),
                      ('## Status section', r'^##+\s*Status\b')):
        if re.search(rx, text, re.M):
            problems.append(f'{label} — not in the canon (open = file exists; history = git)')
    if not techdebt_header.is_living_log(lines):
        # Read as /speckit-revision reads them: a `Filed` below the header leaves its `stale-us` unbuilt.
        (entry,) = techdebt_header.entries(lines)
        header = techdebt_header.labels(entry.lines, entry.first_line)
        for field in ('Next actor', 'Filed', 'Source'):
            if field not in header:
                problems.append(f'missing `- **{field}:**`')
    for entry in techdebt_header.entries(lines):
        found = computed_field_problems(path, entry)
        if entry.heading is None:
            problems += found
        else:
            item = f'`{entry.heading.strip()}` (line {entry.heading_line})'
            problems += [f'{item}: {p}' for p in found]
    return problems


def historical_paths(text):
    """Paths declared historical on a Correction line (or legacy History / Pointer)."""
    found = set()
    for line in text.split('\n'):
        if HISTORICAL_LINE.search(line):
            paths = [m.group(1) for m in CODE_PATH.finditer(line)]
            # "`old` moved to `new`": the last path is the live address and must
            # exist; a lone path is a removal ("`x` has since been removed").
            found |= set(paths[:-1] if len(paths) > 1 else paths)
    return found


def main():
    show_all = '--all' in sys.argv
    if not os.path.isdir('docs') and not os.path.isfile('CLAUDE.md'):
        print('no docs/ and no CLAUDE.md — nothing to check')
        return 0

    docs = committed_docs()
    all_files = set(walk('.'))
    by_basename = {}
    for f in all_files:
        by_basename.setdefault(os.path.basename(f), []).append(f)

    totals = {}
    print(f'== scanned: {len(docs)} committed documents, {len(all_files)} files in tree\n')

    print('== 1. broken links between documents')
    broken = 0
    for doc in docs:
        text = read(doc)
        for m in MD_LINK.finditer(text):
            link = (m.group(1) or m.group(2)).strip()
            if link.startswith('#') or URL_SCHEME.match(link):
                continue
            link = re.split(r'[#?]', link, maxsplit=1)[0]
            base = '' if link.startswith('/') else os.path.dirname(doc)
            target = os.path.normpath(os.path.join(base, link.lstrip('/')))
            if not os.path.exists(target):
                print(f'  {doc}:{line_of(text, m.start())} -> {link}')
                broken += 1
    totals['broken links'] = broken
    print(f'  ({broken})\n')

    print('== 2. code paths named in docs that do not exist')
    strong = weak = declared = 0
    for doc in docs:
        text = read(doc)
        historical = historical_paths(text)
        seen = set()
        whole_target = doc.replace(os.sep, '/').startswith(TARGET_TREES)
        in_target = whole_target
        for lineno, line in enumerate(text.split('\n'), 1):
            h = HEADING.match(line)
            if h and not whole_target:
                title = h.group(2).strip().lower()
                in_target = any(t in title for t in TARGET_HEADINGS)
            for m in CODE_PATH.finditer(line):
                raw = m.group(1)
                if PLACEHOLDER.search(raw) or raw in seen:
                    continue
                seen.add(raw)
                exists, probe = code_path_exists(raw, doc, all_files)
                if exists:
                    continue
                shown = raw if probe in (raw, raw.lstrip('@/')) else f'{raw} (resolved: {probe})'
                where = f'  {doc}:{lineno} -> {shown}'
                if raw in historical or in_target:
                    # Deliberately nonexistent: frozen ADR text under a
                    # Correction line, or a target from Action / DoD.
                    if show_all:
                        print(where + (' [historical]' if raw in historical else ' [target]'))
                    declared += 1
                elif '/' in raw.lstrip('@'):
                    print(where)
                    strong += 1
                else:
                    # Bare filename: an example in prose or a file in a neighbouring repo.
                    if show_all:
                        hint = ' (basename exists elsewhere)' if probe in by_basename else ''
                        print(where + ' [weak]' + hint)
                    weak += 1
    totals['missing code paths'] = strong
    hidden = [f'{n} {label}' for n, label in ((weak, 'weak'), (declared, 'declared')) if n]
    if not show_all and hidden:
        print(f'  ({strong}; {" + ".join(hidden)} hidden — rerun with --all)\n')
    else:
        print(f'  ({strong})\n')

    print('== 3. doc references in code pointing at nothing')
    dangling = 0
    for path in sorted(f for f in all_files if os.path.splitext(f)[1] in CODE_EXT):
        if path.startswith('docs' + os.sep) or GENERATED.search('/' + path):
            continue
        try:
            text = read(path)
        except OSError:
            continue
        for m in DOC_REF_IN_CODE.finditer(text):
            ref = m.group(0)
            if PLACEHOLDER.search(ref) or os.path.exists(ref):
                continue
            print(f'  {path}:{line_of(text, m.start())} -> {ref}')
            dangling += 1
    totals['dangling doc refs in code'] = dangling
    print(f'  ({dangling})\n')

    print('== 4. specs missing from the CLAUDE.md map (unreachable)')
    orphans = 0
    if os.path.isfile('CLAUDE.md') and os.path.isdir('docs/specs'):
        claude = expand_imports('CLAUDE.md')
        block = claude_map_block(claude)
        if block is None:
            print('  (!) map not identified — no CLAUDE.md section links two or more')
            print('      specs; checking against the whole file, which is weaker')
            map_tokens = tokens_of(claude)
        else:
            print(f'  map: «{block[0]}»')
            map_tokens = tokens_of(block[1])
        # Path-scoped rules hold the code-bound half of the map: each loads when
        # a file under its `paths:` is read or written.
        rules = rule_files()
        if rules:
            print(f'  map: + {len(rules)} rules in {RULES_DIR}/')
        for rule in rules:
            map_tokens |= tokens_of(rule_lines(rule))
        file_tokens = tokens_of(claude)
        for spec in sorted(walk('docs/specs', {'.md'}, skip_underscore_dirs=True)):
            if 'template' in os.path.basename(spec):
                continue
            if is_mapped(spec, map_tokens):
                continue
            extra = '' if block is None or not is_mapped(spec, file_tokens) else \
                '  (mentioned in CLAUDE.md, but outside the map)'
            print(f'  {spec}{extra}')
            orphans += 1
    else:
        print('  (skipped: no CLAUDE.md or no docs/specs/)')
    totals['unreachable specs'] = orphans
    print(f'  ({orphans})\n')

    print('== 5. commands named in CLAUDE.md that the project cannot run')
    unknown = 0
    known = project_commands()
    if os.path.isfile('CLAUDE.md') and known:
        lines = expand_imports('CLAUDE.md')
        for rule in rule_files():
            lines += rule_lines(rule)
        for line, _base, src, lineno in lines:
            for m in RUN_CMD.finditer(line):
                name = m.group(1)
                if name not in known:
                    print(f'  {src}:{lineno} -> {name}')
                    unknown += 1
    else:
        print('  (skipped: no CLAUDE.md, or no package.json/Makefile to check against)')
    totals['unknown commands'] = unknown
    print(f'  ({unknown})\n')

    print('== 6. references to a superseded/deprecated ADR, unmarked')
    stale_adr = 0
    adrs = adr_index()
    dead = {n: v for n, v in adrs.items() if v[2]}
    if not adrs:
        print('  (skipped: no docs/adr/)')
    elif not dead:
        print('  (no superseded ADRs to mis-cite)')
    else:
        for doc in docs:
            text = read(doc)
            # A superseding ADR has to discuss the one it revokes — not a finding.
            own = supersedes_of(text)
            for lineno, line in enumerate(text.split('\n'), 1):
                if re.search(r'\*\*(Status|Supersedes|Superseded|History)', line):
                    continue
                hits = {(m.group(1) or m.group(2)).lstrip('0') or '0'
                        for m in ADR_REF.finditer(line)}
                for n in sorted(hits):
                    entry = dead.get(n)
                    if entry is None:
                        continue
                    path, label, reason, heirs = entry[:4]
                    if n in own or os.path.abspath(path) == os.path.abspath(doc):
                        continue
                    if SUPERSEDED_EXCUSE.search(line):
                        continue
                    # A line naming both the dead ADR and its successor misleads nobody.
                    if heirs & hits:
                        continue
                    print(f'  {doc}:{lineno} -> {label} ({reason})')
                    stale_adr += 1
    totals['stale ADR references'] = stale_adr
    print(f'  ({stale_adr})\n')

    print('== 7. techdebt files off the canonical header contract')
    off = 0
    if not os.path.isdir('docs/techdebt'):
        print('  (skipped: no docs/techdebt/)')
    else:
        for f in sorted(os.listdir('docs/techdebt')):
            if not f.endswith('.md') or f in ('README.md', 'techdebt-template.md'):
                continue
            path = os.path.join('docs/techdebt', f)
            problems = techdebt_problems(path)
            if problems:
                print(f'  {path} -> ' + '; '.join(problems))
                off += 1
    totals['techdebt off canon'] = off
    print(f'  ({off})\n')

    print('== 8. ADRs off the canonical header contract')
    off_canon = 0
    if not adrs:
        print('  (skipped: no docs/adr/)')
    else:
        for n in sorted(adrs, key=lambda x: int(x)):
            path, label, _reason, _heir, head = adrs[n]
            body = read(path)
            problems = []
            if re.search(r'\*\*Status:\*\*', head):
                problems.append('**Status:** field in the header')
            if re.search(r'^##+\s*Status\b', body, re.M):
                problems.append('## Status section')
            if re.search(r'\*\*Updated:\*\*', head):
                problems.append('**Updated:** status header')
            if problems:
                print(f'  {path} -> ' + '; '.join(problems))
                off_canon += 1
    totals['ADRs off canon'] = off_canon
    print(f'  ({off_canon})\n')

    print('== 9. Affects globs that match nothing')
    if not adrs:
        print('  (skipped: no docs/adr/)')
        totals['Affects findings'] = 0
    else:
        try:
            found = adr_affects.lint('.')
        except adr_affects.OldPython:
            found = None
            print('  (skipped: Python 3.13+ needed for glob matching)')
        except OSError as e:
            found = None
            print(f'  (skipped: {e})')
        for line in found or []:
            print(f'  {line}')
        totals['Affects findings'] = 'skipped' if found is None else len(found)
        print(f'  ({totals["Affects findings"]})\n')

    print('== summary')
    for k, v in totals.items():
        print(f'  {k}: {v}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
