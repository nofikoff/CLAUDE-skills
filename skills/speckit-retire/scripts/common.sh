#!/usr/bin/env bash
# Shared by the /speckit-retire scripts. Never executed on its own, only sourced with `.`.
#
# Everything the skill ASKS the repository rather than knows in advance lives here. The ladder is
# the same everywhere: env → repo config (`.specify/<file>`) → config next to the skill → default.
# A hard-coded list of code trees would make the skill portable only on paper — in a Go or Node
# repo the "code cites the package" group would go silently empty, and the author would read the
# emptiness as "no references".
#
# Caller contract: ROOT (repo root) and HERE (script dir) are set before calling code_trees /
# code_trees_re / neighbour_repos / genre_table_file / release_dir. speckit_num3 is self-contained.

# Code and tooling trees. Default order: PHP/Laravel, JS/TS, Go, Python, monorepos.
SPECKIT_TREE_DEFAULTS='app src lib libs database tests test cmd internal pkg packages apps modules config routes scripts bootstrap'

# NNN → 003. A non-numeric argument returns 1, so the caller prints its own die instead of a raw
# bash arithmetic error.
speckit_num3() {
  case "${1:-}" in ''|*[!0-9]*) return 1 ;; esac
  printf '%03d' "$((10#$1))"
}

# Dependency and build output never hold a package citation, and walking them hangs the scans
# (src/vendor + src/node_modules is gigabytes). Names are pruned at any depth; the PATHS are
# framework-specific because a bare `storage` or `build` is also a legitimate Go/JS source dir.
SPECKIT_PRUNE_NAMES='.git node_modules vendor .venv venv __pycache__ .next .nuxt .cache coverage target dist'
SPECKIT_PRUNE_PATHS='*/public/build */public/hot */bootstrap/cache */storage/logs */storage/framework */storage/app */storage/debugbar'

# `--exclude-dir=…` flags for a plain grep -r (names only; paths are find's job, see code_grep).
prune_exclude_flags() {
  local n
  for n in $SPECKIT_PRUNE_NAMES; do printf -- '--exclude-dir=%s\n' "$n"; done
}

# grep -EnI over the code trees given as $2… with the prune lists applied; $1 is the regex.
# find prunes before grep sees a byte, so the cost does not depend on the size of vendor/.
code_grep() {
  local re="$1" n p; shift
  local args=()
  for n in $SPECKIT_PRUNE_NAMES; do args+=(-o -name "$n"); done
  for p in $SPECKIT_PRUNE_PATHS; do args+=(-o -path "$p"); done
  find "$@" \( "${args[@]:1}" \) -prune -o -type f -print0 2>/dev/null \
    | xargs -0 grep -EnIH -- "$re" 2>/dev/null || true
}

# Journal primitives live here because package resolution needs them in every script.
LEDGER_RELATIVE="specs/RETIRED.md"

repo_root() { git rev-parse --show-toplevel 2>/dev/null || die "не репозиторий git" 3; }
ledger_path() { printf '%s/%s' "$(repo_root)" "$LEDGER_RELATIVE"; }

# Event rows: the first cell is a number. The header and separator fall out on the same test.
event_rows() {
  local f; f="$(ledger_path)"
  [ -f "$f" ] || return 0
  grep -E '^\| *[0-9]{3,} *\|' "$f" 2>/dev/null || true
}

# Cell N of a table row (1 = number, 2 = slug, 3 = event, 4 = sha, 5 = release, 6 = MR). Only the
# note (7) may hold a `|`, escaped as `\|`, so cells 1–6 split safely on the raw pipe.
cell() {
  printf '%s' "$1" | awk -v n="$2" -F'|' '{gsub(/^[ \t]+|[ \t]+$/, "", $(n+1)); print $(n+1)}'
}

normalize() { printf '%s' "$((10#$(printf '%s' "$1" | sed 's/^0*//;s/^$/0/')))"; }

# Distinct journal slugs of a number.
journal_slugs() {
  local want row; want="$(normalize "$1")"
  event_rows | while IFS= read -r row; do
    [ "$(normalize "$(cell "$row" 1)")" = "$want" ] && cell "$row" 2
  done | sort -u
}

# Resolve a package argument — `NNN` or `NNN-slug` (a leading `specs/` and a trailing `/` are
# tolerated). Sets PKG_NUM3, PKG_SLUG, PKG_KEY (`NNN-slug`), PKG_DIR (`specs/NNN-slug` when it is
# in the tree, else empty) and PKG_SHARED (1 when another package, in the tree or in the journal,
# carries the same number). A bare number is accepted only when the tree and the journal together
# name exactly one slug; otherwise exit 2 with the candidates. Candidates are the UNION, so a live
# directory under one slug and a journal row under another are two packages, never one.
resolve_pkg() {
  local arg="${1:-}" num slug="" root cands c n=0 dir
  arg="${arg#specs/}"; arg="${arg%/}"
  case "$arg" in [0-9]*-?*) num="${arg%%-*}"; slug="${arg#*-}" ;; *) num="$arg" ;; esac
  PKG_NUM3="$(speckit_num3 "$num")" || die "пакет задаётся как NNN или NNN-slug, получено '${1:-}'"
  root="$(repo_root)"
  cands="$(
    for dir in "$root"/specs/"$PKG_NUM3"-*/; do
      [ -d "$dir" ] && basename "$dir" | sed "s/^$PKG_NUM3-//"
    done
    journal_slugs "$PKG_NUM3"
  )"
  cands="$(printf '%s\n' "$cands" | grep -v '^$' | sort -u || true)"
  n="$(printf '%s' "$cands" | grep -c . || true)"
  if [ -z "$slug" ]; then
    if [ "$n" -gt 1 ]; then
      printf 'номер %s неоднозначен — под ним несколько пакетов (дерево и журнал вместе):\n' "$PKG_NUM3" >&2
      printf '%s\n' "$cands" | sed "s/^/  $PKG_NUM3-/" >&2
      die "укажи пакет целиком: NNN-slug" 2
    fi
    slug="$cands"
  fi
  PKG_SLUG="$slug"
  PKG_SHARED=0
  [ "$(printf '%s\n' "$cands" | grep -vxF -- "$slug" | grep -c . || true)" -gt 0 ] && PKG_SHARED=1
  if [ -n "$slug" ]; then PKG_KEY="$PKG_NUM3-$slug"; else PKG_KEY="$PKG_NUM3"; fi
  PKG_DIR=""
  [ -n "$slug" ] && [ -d "$root/specs/$PKG_KEY" ] && PKG_DIR="specs/$PKG_KEY"
  return 0
}

# Rows of the (number, slug) pair resolved by resolve_pkg.
pkg_rows() {
  local want row; want="$(normalize "$PKG_NUM3")"
  [ -n "$PKG_SLUG" ] || return 0
  event_rows | while IFS= read -r row; do
    [ "$(normalize "$(cell "$row" 1)")" = "$want" ] && [ "$(cell "$row" 2)" = "$PKG_SLUG" ] && printf '%s\n' "$row"
  done
}

# List from the first non-empty rung. $1 — the env value (may be empty), $2 — the config file
# name. One item per line; blank lines and comments are dropped.
speckit_list() {
  local value="${1:-}" conf="${2:-}" f
  if [ -n "$value" ]; then
    printf '%s' "$value" | tr ':' '\n' | grep -vE '^[[:space:]]*$' || true
    return 0
  fi
  for f in "$ROOT/.specify/$conf" "$HERE/$conf"; do
    [ -f "$f" ] || continue
    grep -vE '^[[:space:]]*(#|$)' "$f" 2>/dev/null || true
    return 0
  done
  return 1
}

# The trees from the list that actually exist in this repository.
code_trees() {
  local list d
  list="$(speckit_list "${SPECKIT_CODE_TREES:-}" code-trees.conf)" || list=""
  [ -n "$list" ] || list="$SPECKIT_TREE_DEFAULTS"
  for d in $list; do
    d="${d%/}"
    [ -n "$d" ] && [ -d "$ROOT/$d" ] && printf '%s\n' "$d"
  done
  return 0
}

# The same trees as a grep alternation: app|src|tests. Empty when none exists.
code_trees_re() { code_trees | tr '\n' '|' | sed 's/|$//'; }

# Neighbour repos for the "another team" gate. The list is a fact of the repo, so it lives there.
neighbour_repos() { speckit_list "${SPECKIT_NEIGHBOUR_REPOS:-}" neighbours.conf || true; }

# Genre table = a markdown table whose header row names the genre column (English or Russian) or
# has a `Home` / `Дом` column (the /docs-for-agents receivers table, a repo ADR's routing table),
# followed by a separator row. A mere mention of the word does not count. Cyrillic is matched as
# literal words, never inside [...]: a byte-oriented awk would read a bracket of multibyte letters
# as a set of bytes and match any Cyrillic line.
GENRE_AWK='
  function is_row(l) { return l ~ /^[ \t]*\|/ }
  function is_head(l) {
    return is_row(l) && (l ~ /[Gg]enre|GENRE|Жанр|жанр|ЖАНР/ || l ~ /\|[ \t]*(Home|Дом)[ \t]*\|/)
  }
  function is_sep(l)  { return l ~ /^[ \t]*\|[ \t:|-]+$/ }
  { line[NR] = $0 }
'

has_genre_table() {
  awk "$GENRE_AWK"'
    END { for (i = 1; i < NR; i++) if (is_head(line[i]) && is_sep(line[i+1])) { print "y"; exit } }
  ' "$ROOT/$1" | grep -q y
}

# A table whose package row hands routing on — "`specs/NNN-<slug>/`; when it merges, its content is
# routed by the Decision table of ADR-132" — maps genres to homes, while retire needs a map of
# package contents, so that row is followed: its markdown link, else its `ADR-NNN` resolved to
# docs/adr/adr-NNN-*.md. Prints the ROOT-relative target; empty when there is no such row or the
# target holds no genre table.
package_row_target() {
  local f="$1" ref target="" n
  ref="$(awk "$GENRE_AWK"'
    END {
      for (i = 1; i < NR; i++) {
        if (!(is_head(line[i]) && is_sep(line[i+1]))) continue
        for (j = i + 2; j <= NR && is_row(line[j]); j++) {
          if (line[j] !~ /specs\/(NNN|[0-9])/) continue
          if (match(line[j], /\]\([^)# ]+/)) { print "link " substr(line[j], RSTART + 2, RLENGTH - 2); exit }
          if (match(line[j], /ADR-[0-9]+/)) { print "adr " substr(line[j], RSTART + 4, RLENGTH - 4); exit }
        }
      }
    }
  ' "$ROOT/$f")"
  case "$ref" in
    link\ *)
      target="$(dirname "$f")/${ref#link }"; target="${target#./}" ;;
    adr\ *)
      n="$(speckit_num3 "${ref#adr }")" || return 0
      target="$(cd "$ROOT" && ls docs/adr/adr-"$n"-*.md 2>/dev/null | head -1)" ;;
    *) return 0 ;;
  esac
  [ -n "$target" ] && [ -f "$ROOT/$target" ] && has_genre_table "$target" && printf '%s' "$target"
  return 0
}

# The table itself, or where it lives: CLAUDE.md / docs/CLAUDE.md carrying the table wins, unless its
# package row hands routing on (package_row_target); else a line there saying "genre table" /
# "таблица жанров" followed by a markdown link sends us to the linked file — a repo that keeps its
# routing in an ADR points at it rather than copying it.
# Prints a ROOT-relative path; empty when nothing qualifies.
genre_table_file() {
  local f link target
  for f in "CLAUDE.md" "docs/CLAUDE.md"; do
    [ -f "$ROOT/$f" ] && has_genre_table "$f" || continue
    target="$(package_row_target "$f")"
    printf '%s' "${target:-$f}"
    return 0
  done
  for f in "CLAUDE.md" "docs/CLAUDE.md"; do
    [ -f "$ROOT/$f" ] || continue
    link="$(awk '
      {
        if (!match($0, /[Gg]enre table|таблица жанров|Таблица жанров/)) next
        rest = substr($0, RSTART + RLENGTH)
        if (!match(rest, /\]\([^)# ]+/)) next
        print substr(rest, RSTART + 2, RLENGTH - 2); exit
      }
    ' "$ROOT/$f")"
    [ -n "$link" ] || continue
    target="$(dirname "$f")/$link"; target="${target#./}"
    [ -f "$ROOT/$target" ] && has_genre_table "$target" && { printf '%s' "$target"; return 0; }
  done
  return 0
}

# Where release records live: $1 (the --release-dir flag or env) if given, else the first
# backticked DIRECTORY path in a release row of the genre table, else `deployment/releases` when
# that directory exists. A backticked file (`deployment/RELEASE.md`, the open checklist) is skipped,
# not reduced to its parent: its parent is where the next release is prepared, not where closed
# ones are kept. The result is cut at the first placeholder (`<date>`, `*`). Empty when nothing
# names one — callers decide whether that is a failure.
SPECKIT_RELEASE_DIR_DEFAULT='deployment/releases'

release_dir() {
  local flag="${1:-}" f d=""
  if [ -n "$flag" ]; then printf '%s' "${flag%/}"; return 0; fi
  f="$(genre_table_file)"
  [ -n "$f" ] && d="$(awk "$GENRE_AWK"'
    END {
      for (i = 1; i < NR; i++) {
        if (!(is_head(line[i]) && is_sep(line[i+1]))) continue
        for (j = i + 2; j <= NR && is_row(line[j]); j++) {
          if (line[j] !~ /[Rr]elease|RELEASE|Релиз|релиз/) continue
          rest = line[j]
          while (match(rest, /`[^`]+`/)) {
            p = substr(rest, RSTART + 1, RLENGTH - 2); rest = substr(rest, RSTART + RLENGTH)
            sub(/\/+$/, "", p); n = p; sub(/.*\//, "", n)
            if (p ~ /\// && n !~ /\./) { print p; exit }
          }
        }
      }
    }
  ' "$ROOT/$f")"
  if [ -n "$d" ]; then
    d="${d%%<*}"; d="${d%%\**}"; d="${d%/}"
  fi
  if [ -z "$d" ] && [ -d "$ROOT/$SPECKIT_RELEASE_DIR_DEFAULT" ]; then
    d="$SPECKIT_RELEASE_DIR_DEFAULT"
  fi
  printf '%s' "$d"
}

# The canonical base order, copied into speckit-gates, roadmap, pr-describe, orchestrate-plan and
# review2's common.md; review2/scripts/check-contract.sh fails on a copy that disagrees. Remote
# before local, because a local base ref nobody pulls lags the remote one.
default_base() {
  local r head
  head="$(git symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null || true)"
  for r in origin/staging staging "$head" origin/main main origin/master master; do
    [ -n "$r" ] || continue
    git rev-parse --verify --quiet "$r^{commit}" >/dev/null 2>&1 && { printf '%s' "$r"; return 0; }
  done
  return 1
}
