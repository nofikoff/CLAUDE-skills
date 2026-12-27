#!/usr/bin/env bash
# Mechanical half of /init: where this repo stands against the ~/.claude conventions.
#
# Read-only, no network. One TSV row per check: check <TAB> status <TAB> evidence <TAB> fix.
# Status is ok | warn | fail | n-a, or `pending` for a row only the model can settle (get-id is MCP,
# unreachable from a shell; whether the constitution is a pointer file, or a before_specify hook
# branches, is reading, not grep).
#
# Usage: baseline.sh            (from anywhere inside the repo)
# Exit:  0 — no fail; 1 — at least one fail; 2 — not runnable.

# The perl programs below are single-quoted on purpose: their $ belongs to perl, not to the shell.
# shellcheck disable=SC2016

set -uo pipefail

SKILLS="$HOME/.claude/skills"
ADR_TEMPLATE="$SKILLS/docs-for-agents/templates/adr-template.md"
DOCS_DOCTOR="$SKILLS/docs-for-agents/scripts/docs-doctor.py"
GATES="$SKILLS/speckit-gates/scripts/gates.sh"
SPECKIT_INIT='specify init --here --force --non-interactive --integration claude --script sh'

rc=0
row() {
    printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4"
    if [[ "$2" == fail ]]; then rc=1; fi
}

# Tracked plus untracked-but-not-ignored: an ADR written in this branch and not yet added still counts.
repo_files() { git ls-files -z --cached --others --exclude-standard -- "$@" 2>/dev/null; }

# Prints the path once per Cyrillic heading, outside fenced blocks and with code spans masked —
# the same rule AdrFileParser applies, so the counts agree with the reference test.
cyrillic_headings() {
    xargs -0 perl -CSD -ne '
        if (/^ {0,3}(?:```|~~~)/) { $f = !$f }
        elsif (!$f && /^#{1,6} /) { (my $l = $_) =~ s/(`+).+?\1/x/g; print "$ARGV\n" if $l =~ /\p{Cyrillic}/ }
        $f = 0 if eof;
    ' 2>/dev/null
}

root=$(git rev-parse --show-toplevel 2>/dev/null) || {
    row git fail "not inside a git repository" "git init"
    exit 1
}
cd "$root" || exit 2

# --- Spec Kit ---------------------------------------------------------------

if [[ -d .specify ]]; then
    integration=$(sed -n 's/^  "integration": "\([^"]*\)".*/\1/p' .specify/integration.json 2>/dev/null | head -1)
    recorded=$(sed -n 's/.*"version": "\([^"]*\)".*/\1/p' .specify/integration.json 2>/dev/null | head -1)
    if [[ "$integration" == claude ]]; then
        row speckit.install ok "integration=claude, recorded version ${recorded:-unknown}" -
    else
        row speckit.install warn "integration=${integration:-unknown}, recorded version ${recorded:-unknown}" "specify integration install claude"
    fi

    # The recorded version lies once scripts are upgraded by hand, so the capability is what is checked:
    # without it pinned sessions stamp the shared feature.json (~/.claude/rules/speckit-session-feature.md).
    common=.specify/scripts/bash/common.sh
    if [[ ! -f "$common" ]]; then
        row speckit.no-persist fail "no $common" "specify integration upgrade claude"
    elif grep -q SPECIFY_FEATURE_NO_PERSIST "$common"; then
        row speckit.no-persist ok "$common honours SPECIFY_FEATURE_NO_PERSIST" -
    else
        row speckit.no-persist warn "$common predates SPECIFY_FEATURE_NO_PERSIST (Spec Kit < 1.0.11)" "specify integration upgrade claude"
    fi

    # /speckit-specify runs every enabled before_specify hook, and the git extension's creates a branch
    # (~/.claude/rules/spec-kit.md §Spec Kit command set: it stays off). CPAN::Meta::YAML ships with perl; stock
    # python3 has no yaml. Enabled = `enabled` not explicitly false, the rule speckit-specify applies:
    # 0, ~ and an empty value count as enabled. A null command is no hook.
    extensions=.specify/extensions.yml
    if [[ ! -f "$extensions" ]]; then
        row speckit.branch-hook ok "no $extensions" -
    else
        # stderr apart from stdout: perl warns on success too (a locale it cannot set), and those are not hook lines.
        errf=$(mktemp) || errf=/dev/null
        hooks=$(perl -CSD -e '
            eval { require CPAN::Meta::YAML; 1 } or exit 3;
            my $docs = eval { CPAN::Meta::YAML->read($ARGV[0]) };
            my $err = $@ || ($docs ? "" : CPAN::Meta::YAML->errstr || "empty document");
            if ($err) { $err =~ s/ at \S+ line \d+.*//s; $err =~ s/\s+/ /g; print $err; exit 2 }
            my $h = ref $docs->[0] eq "HASH" ? $docs->[0]{hooks} : undef;
            my $list = ref $h eq "HASH" ? $h->{before_specify} : undef;
            for my $e (ref $list eq "ARRAY" ? @$list : ()) {
                next unless ref $e eq "HASH";
                # Every hook field is a scalar; CPAN::Meta::YAML reads an empty last value of an entry as the entries after it.
                if (grep { ref } values %$e) { print "an empty value ends a before_specify entry and hides the entries after it from this parser - give it a value"; exit 2 }
                my ($cmd, $ext) = map { defined($_) && !/^null$/i ? $_ : undef } @$e{qw(command extension)};
                next unless defined $cmd && length $cmd;
                next if defined $e->{enabled} && $e->{enabled} =~ /^(?:false|no|off)$/i;
                print +($ext // "?"), "\t$cmd\n";
            }
        ' "$extensions" 2>"$errf")
        prc=$?
        err=$(tr -s '[:space:]' ' ' <"$errf"); [[ "$errf" == /dev/null ]] || rm -f "$errf"
        if [[ "$prc" -eq 3 || "$prc" -eq 127 ]]; then
            row speckit.branch-hook warn "perl/CPAN::Meta::YAML unavailable, before_specify not checked" "read before_specify in $extensions by hand, or install perl (CPAN::Meta::YAML is a core module)"
        elif [[ "$prc" -ne 0 ]]; then
            row speckit.branch-hook warn "$extensions unreadable, before_specify not checked: ${hooks:-$err}" "fix the YAML (block style: flow collections are not parsed here), re-run"
        elif [[ -z "$hooks" ]]; then
            row speckit.branch-hook ok "no enabled before_specify hook in $extensions" -
        else
            listed=$(awk -F'\t' '{print $2 " (" $1 ")"}' <<<"$hooks" | paste -sd, - | sed 's/,/, /g')
            disable=$(cut -f1 <<<"$hooks" | sort -u | sed -e 's/^?$/delete the entry with no extension from the file/' -e '/^delete/!s/^/specify extension disable /' \
                | paste -sd';' - | sed 's/;/; /g')
            if cut -f2 <<<"$hooks" | grep -qx 'speckit.git.feature'; then
                row speckit.branch-hook fail "before_specify enabled: $listed — /speckit-specify creates a branch" "$disable"
            else
                row speckit.branch-hook pending "before_specify enabled: $listed — whether it creates or switches a branch is the model's" "$disable, if it does"
            fi
        fi
    fi

    constitution=.specify/memory/constitution.md
    if [[ ! -f "$constitution" ]]; then
        row speckit.constitution fail "no $constitution" /speckit-constitution
    elif grep -qE '\[(PROJECT_NAME|PRINCIPLE_1_NAME)\]' "$constitution"; then
        row speckit.constitution fail "$constitution is the unfilled template" /speckit-constitution
    else
        row speckit.constitution pending "$constitution, $(wc -l <"$constitution" | tr -d ' ') lines — pointer-file reading is the model's" /speckit-constitution
    fi
else
    row speckit.install fail "no .specify/" "$SPECKIT_INIT"
fi

if [[ -f "$SKILLS/speckit-specify/SKILL.md" ]]; then
    row speckit.commands ok "user-level ~/.claude/skills/speckit-*" -
elif [[ -f .claude/skills/speckit-specify/SKILL.md ]]; then
    row speckit.commands ok "repo-level .claude/skills/speckit-*" -
else
    row speckit.commands fail "no speckit-specify skill at user or repo level" "$SPECKIT_INIT"
fi

# --- Spec Kit packages --------------------------------------------------------

shopt -s nullglob
packages=(specs/[0-9][0-9][0-9]-*/)
shopt -u nullglob

if [[ ! -d specs ]]; then
    row specs.journal n-a "no specs/" -
else
    if [[ -f specs/RETIRED.md ]]; then
        row specs.journal ok "specs/RETIRED.md present" -
    else
        # The journal opens on the first retire event (speckit-retire SKILL.md), so absence is not drift.
        row specs.journal n-a "no package retired yet — specs/RETIRED.md opens on the first event" -
    fi
    # One summary row first: a repo with twenty merged-but-unretired packages otherwise buries the
    # rest of the table; the per-package rows follow for whoever acts on them.
    open_gates=(); package_rows=()
    # ${a[@]+"${a[@]}"}: an empty array under set -u is an error in the bash 3.2 macOS ships.
    for p in ${packages[@]+"${packages[@]}"}; do
        p=${p%/}
        out=$(bash "$GATES" status --package "$p" 2>&1); grc=$?
        case "$grc" in
            0) package_rows+=("$(row "specs.${p#specs/}" ok "all scored gates fresh at HEAD" -)") ;;
            1) next=$(sed -n 's/^Первый незакрытый: //p' <<<"$out")
               open_gates+=("${next%% → *}")
               package_rows+=("$(row "specs.${p#specs/}" warn "first open gate: ${next%% → *}" "${next#* → }")") ;;
            *) open_gates+=(error)
               package_rows+=("$(row "specs.${p#specs/}" warn "gates.sh: $(tail -1 <<<"$out")" "/speckit-gates $p")") ;;
        esac
    done
    if [[ ${#packages[@]} -eq 0 ]]; then
        row specs.packages n-a "no specs/NNN-* packages" -
    elif [[ ${#open_gates[@]} -eq 0 ]]; then
        row specs.packages ok "${#packages[@]} packages, all gates fresh" -
    else
        tally=$(printf '%s\n' "${open_gates[@]}" | sort | uniq -c | sort -rn | awk '{printf "%s%s×%s", (NR > 1 ? ", " : ""), $2, $1}')
        row specs.packages warn "${#open_gates[@]} of ${#packages[@]} with an open gate: $tally" "per package below; merged ones → /speckit-retire NNN"
    fi
    if [[ ${#package_rows[@]} -gt 0 ]]; then printf '%s\n' "${package_rows[@]}"; fi
fi

# --- Numbering ----------------------------------------------------------------

# Two documents on one number is what get-id exists to prevent; a duplicate here predates it or bypassed it.
dup_specs=$(printf '%s\n' ${packages[@]+"${packages[@]}"} | sed -n 's|^specs/\([0-9][0-9]*\)-.*|\1|p' | sort | uniq -d | paste -sd, -)
dup_adrs=$(repo_files 'docs/adr/adr-[0-9]*.md' | tr '\0' '\n' | sed -n 's|.*/adr-\([0-9][0-9]*\)-.*|\1|p' | sort | uniq -d | paste -sd, -)
if [[ -z "$dup_specs$dup_adrs" ]]; then
    row numbers.unique ok "no package or ADR number taken twice" -
else
    row numbers.unique warn "taken twice —${dup_specs:+ specs: $dup_specs}${dup_adrs:+ ADR: $dup_adrs}" "renumber one of each pair with a number from get-id next_id"
fi

# --- Documentation ------------------------------------------------------------

if [[ -f CLAUDE.md ]]; then
    row claude.md ok "CLAUDE.md, $(wc -l <CLAUDE.md | tr -d ' ') lines" -
else
    row claude.md fail "no CLAUDE.md" "/docs-for-agents init"
fi

if [[ ! -d docs ]]; then
    row docs.skeleton fail "no docs/" "/docs-for-agents init"
else
    missing=()
    for d in adr specs techdebt; do [[ -d "docs/$d" ]] || missing+=("docs/$d"); done
    if [[ ${#missing[@]} -eq 0 ]]; then
        row docs.skeleton ok "docs/{adr,specs,techdebt}" -
    else
        row docs.skeleton warn "missing: ${missing[*]}" /docs-for-agents
    fi
fi

if ! command -v python3 >/dev/null; then
    row docs.doctor n-a "no python3" "/docs-for-agents (checks by hand)"
elif [[ ! -d docs && ! -f CLAUDE.md ]]; then
    row docs.doctor n-a "no docs/ and no CLAUDE.md" "/docs-for-agents init"
else
    report=$(python3 "$DOCS_DOCTOR" 2>/dev/null | sed -n '/^== summary/,$p')
    summary=$(sed -n 's/^  \(.*\): \([0-9][0-9]*\)$/\1=\2/p' <<<"$report")
    # A section the interpreter cannot run reports `skipped`, not a count; name it rather than call it zero.
    skipped=$(sed -n 's/^  \(.*\): skipped$/\1/p' <<<"$report" | paste -sd, - | sed 's/,/, /g')
    nonzero=$(grep -v '=0$' <<<"$summary" | paste -sd, - | sed 's/,/, /g')
    if [[ -z "$summary" ]]; then
        row docs.doctor warn "docs-doctor.py printed no summary" /docs-for-agents
    elif [[ -z "$nonzero" ]]; then
        row docs.doctor ok "all sections zero${skipped:+; skipped: $skipped}" -
    else
        row docs.doctor warn "$nonzero" "/docs-for-agents audit"
    fi
fi

# --- ADR contract -------------------------------------------------------------

adr_files=()
while IFS= read -r -d '' f; do adr_files+=("$f"); done < <(repo_files 'docs/adr/adr-[0-9]*.md')

if [[ ! -d docs/adr ]]; then
    for c in adr.template adr.rejected adr.headings adr.test; do row "$c" n-a "no docs/adr/" -; done
else
    if [[ ! -f docs/adr/adr-template.md ]]; then
        row adr.template fail "no docs/adr/adr-template.md" "copy ~/.claude/skills/docs-for-agents/templates/adr-template.md"
    elif cmp -s docs/adr/adr-template.md "$ADR_TEMPLATE"; then
        row adr.template ok "identical to the docs-for-agents template" -
    else
        # Never a blind copy: a repo ahead of the canon (work-backend carries `(partial)` and a
        # Context matrix) would lose grammar its own contract tests parse.
        changed=$(diff docs/adr/adr-template.md "$ADR_TEMPLATE" | grep -c '^[<>]')
        row adr.template warn "differs from the docs-for-agents template ($changed lines)" "/docs-for-agents — reconcile, do not overwrite"
    fi

    if [[ ${#adr_files[@]} -eq 0 ]]; then
        for c in adr.rejected adr.headings adr.test; do row "$c" n-a "no ADRs in docs/adr/" -; done
    else
        # Fully superseded = a `Superseded by:` item without `(partial)`; such an ADR is exempt
        # (AdrRecord::state in the reference implementation).
        without=$(printf '%s\0' "${adr_files[@]}" | xargs -0 perl -CSD -ne '
            if (/^ {0,3}(?:```|~~~)/) { $f = !$f }
            elsif (!$f) {
                (my $l = $_) =~ s/(`+).+?\1/x/g;
                $r = 1 if $l =~ /^\s*- \*\*Rejected: .+?\.\*\*/;
                if ($l =~ /^[>-] .*\*\*Superseded by:\*\*\s*(.*)$/) {
                    my $v = $1; $v =~ s/ · \*\*.*//;
                    for (split / · /, $v) { $s = 1 if /ADR-\d/ && !/\(partial\)/ }
                }
            }
            if (eof) {
                my ($n) = $ARGV =~ m{adr-0*(\d+)};
                print "$n\n" unless $r || $s;
                ($f, $r, $s) = (0, 0, 0);
            }
        ' 2>/dev/null | sort -n | paste -sd, -)
        if [[ -z "$without" ]]; then
            row adr.rejected ok "${#adr_files[@]} ADRs, every one in force names a Rejected line" -
        else
            count=$(tr ',' '\n' <<<"$without" | wc -l | tr -d ' ')
            row adr.rejected warn "$count without \`- **Rejected: …**\`: ADR $without" "/docs-for-agents (§ADR contract, sorting recipe)"
        fi

        hits=$(printf '%s\0' "${adr_files[@]}" | cyrillic_headings | wc -l | tr -d ' ')
        if [[ "$hits" -eq 0 ]]; then
            row adr.headings ok "no Cyrillic headings in ADRs" -
        else
            files=$(printf '%s\0' "${adr_files[@]}" | cyrillic_headings | sort -u | wc -l | tr -d ' ')
            row adr.headings warn "$hits Cyrillic headings in $files ADRs" "/docs-for-agents (§ADR contract)"
        fi

        tests=$(git grep -l --untracked -e 'Rejected:' -- '*.php' '*.py' '*.ts' '*.js' '*.go' '*.rb' '*.java' '*.kt' '*.rs' '*.cs' '*.swift' 2>/dev/null \
            | grep -iE '(^|/)(tests?|spec|__tests__)/|[._-](test|spec)\.' | head -3 | paste -sd, - | sed 's/,/, /g')
        if [[ -n "$tests" ]]; then
            row adr.test ok "$tests" -
        else
            row adr.test warn "no test code mentions \`Rejected:\`" "/docs-for-agents (§ADR contract: port the contract test)"
        fi
    fi
fi

# --- Headings outside ADRs ----------------------------------------------------

# Translated when the file is next touched (~/.claude/CLAUDE.md §Documentation), so a count, never a fail.
heading_hits=$(repo_files 'docs/*.md' 'specs/*.md' ':(exclude)docs/adr/*' | cyrillic_headings)
if [[ -z "$heading_hits" ]]; then
    row docs.headings ok "no Cyrillic headings in docs/ and specs/ outside ADRs" -
else
    by_tree=$(awk -F/ '{t = ($1 == "docs" && NF > 2) ? $1 "/" $2 : $1; n[t]++} END {for (t in n) print t "=" n[t]}' <<<"$heading_hits" \
        | sort | paste -sd, - | sed 's/,/, /g')
    row docs.headings warn "$(wc -l <<<"$heading_hits" | tr -d ' ') Cyrillic headings: $by_tree" "translate when the file is next touched"
fi

# --- .gitignore -----------------------------------------------------------------

# Only a pattern from the repo's own .gitignore counts: a global excludesFile or .git/info/exclude
# is invisible to the rest of the team.
for probe in local:docs/_local playwright:.playwright-mcp; do
    name=${probe%%:*}; dir=${probe#*:}
    source=$(git check-ignore -v --no-index "$dir/probe" 2>/dev/null | cut -d: -f1)
    if [[ -n "$source" && "$source" != /* && "$source" != .git/* ]]; then
        row "gitignore.$name" ok "$dir/ ignored by $source" -
    else
        row "gitignore.$name" fail "${source:+ignored only by $source — not shared; }$dir/ not in the repo .gitignore" "add $dir/ to .gitignore"
    fi
done

# --- get-id ---------------------------------------------------------------------

if origin=$(git remote get-url origin 2>/dev/null); then
    row get-id pending "origin $origin — resolve_project is the model's" "get-id admin"
else
    row get-id fail "no origin remote — get-id keys projects by it" "git remote add origin <url>"
fi

exit "$rc"
