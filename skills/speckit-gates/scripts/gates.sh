#!/usr/bin/env bash
# Spec Kit pipeline gates: what has been run against a feature package, and how stale it is.
#
# Freshness is measured in commits, not in checkmarks: a gate is recorded with the sha it ran
# on, so "analyze passed" decays automatically as the branch moves. The two gates that leave no
# trace in the package (analyze is read-only; converge writes nothing when it finds no gap) are
# the only reason the ledger exists at all — everything else is derived from the files.
#
# Scored gates decide the exit code. Informational ones (converge unless implement was
# interrupted, retire always, revision on a package created by REVISION_SINCE) print status:INFO
# with the fact in the detail and never fail.
#
# Usage:
#   gates.sh status [--package DIR] [--base REF]
#   gates.sh record <gate> <outcome> [--package DIR] [--note TEXT] [--commit SHA]
#
# Exit: 0 — every scored gate fresh; 1 — something missing or stale; 2 — usage/lookup error.

set -euo pipefail

GATES_ORDER=(specify revision clarify plan checklist tasks analyze implement converge retire)
LEDGER_GATES=(analyze converge)
# The date of the commit that introduced the revision gate. A package created on or before it
# predates the revision step of /speckit-specify, so its missing line is a fact, not a debt.
REVISION_SINCE="2026-11-08"

die() { printf 'gates: %s\n' "$1" >&2; exit 2; }

repo_root() { git rev-parse --show-toplevel 2>/dev/null || die "не репозиторий git"; }

# A retired package is a terminal state, not a typo in the argument: the answer is already in
# specs/RETIRED.md, and "no package directory" would send the reader looking for what is recorded.
# Empty when the ledger, the script or the event is absent — the message then stays as before.
RETIRE_LEDGER_SH="$HOME/.claude/skills/speckit-retire/scripts/ledger.sh"

# NNN-slug of a package path: the journal keys on the pair, since two packages may share a number.
pkg_number() { printf '%s' "$1" | sed -n 's|.*specs/\(0*[0-9][0-9]*-[^/]*\).*|\1|p'; }

retire_state() {
    local root="$1" num="$2"
    [[ -n "$num" && -f "$root/specs/RETIRED.md" && -x "$RETIRE_LEDGER_SH" ]] || return 0
    ( cd "$root" && "$RETIRE_LEDGER_SH" state "$num" 2>/dev/null ) || true
}

retired_note() {
    local root="$1" pkg="$2" num state sha
    num=$(pkg_number "$pkg")
    state=$(retire_state "$root" "$num")
    case "$state" in retired|abandoned) ;; *) return 1 ;; esac
    sha=$( cd "$root" && "$RETIRE_LEDGER_SH" sha "$num" 2>/dev/null || true )
    printf 'пакет %s снят из дерева (%s, sha %s). Gate по нему больше не считаются; содержимое — /speckit-retire --restore %s' \
        "$pkg" "$state" "${sha:-нет в журнале}" "$num"
}

# Same order in speckit-gates, speckit-retire and roadmap: remote before local, because a local
# base ref nobody pulls lags the remote one and inflates the branch diff.
detect_base() {
    local r
    if [[ -n "${OPT_BASE:-}" ]]; then
        git rev-parse --verify --quiet "$OPT_BASE^{commit}" >/dev/null || die "база '$OPT_BASE' не резолвится"
        printf '%s' "$OPT_BASE"; return 0
    fi
    for r in origin/staging staging "$(git symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null || true)" \
             origin/main main origin/master master; do
        [[ -n "$r" ]] || continue
        git rev-parse --verify --quiet "$r^{commit}" >/dev/null && { printf '%s' "$r"; return 0; }
    done
    printf ''
}

# Package resolution, in descending order of how explicit the signal is.
# feature.json is deliberately NOT first: it is repo-global state that survives branch switches
# and therefore points at the previous feature more often than anyone expects.
resolve_package() {
    local root="$1" base="$2" explicit="$3"
    if [[ -n "$explicit" ]]; then
        if [[ ! -d "$root/$explicit" && ! -d "$explicit" ]]; then
            local note
            note=$(retired_note "$root" "$explicit") && die "$note"
            die "нет каталога пакета: $explicit"
        fi
        # git prints the physical toplevel, so a path through a symlink like /tmp keeps its prefix.
        [[ "$explicit" == /* ]] && explicit="$(cd "$explicit" && pwd -P)"
        printf '%s' "${explicit#"$root/"}"
        return 0
    fi

    # The session's own pin (~/.claude/hooks/speckit_feature.sh turns it into this env var),
    # above the branch diff because a branch touching one package says nothing about which of
    # two parallel sessions is asking — and the pin is the answer they gave by hand.
    if [[ -n "${SPECIFY_FEATURE_DIRECTORY:-}" ]]; then
        local pinned="${SPECIFY_FEATURE_DIRECTORY#"$root/"}"
        if [[ -d "$root/$pinned" ]]; then
            printf '%s' "$pinned"
            return 0
        fi
    fi

    local from_diff=()
    if [[ -n "$base" ]]; then
        while IFS= read -r line; do [[ -n "$line" ]] && from_diff+=("$line"); done < <(
            git -C "$root" diff --name-only "$base...HEAD" -- specs/ 2>/dev/null \
                | awk -F/ 'NF>2 {print $1"/"$2}' | sort -u
        )
    fi

    if [[ ${#from_diff[@]} -eq 1 ]]; then
        printf '%s' "${from_diff[0]}"
        return 0
    fi
    if [[ ${#from_diff[@]} -gt 1 ]]; then
        printf 'gates: ветка трогает несколько пакетов — укажи --package:\n' >&2
        printf '  %s\n' "${from_diff[@]}" >&2
        exit 2
    fi

    local fj="$root/.specify/feature.json"
    if [[ -f "$fj" ]]; then
        local fd
        fd=$(sed -n 's/.*"feature_directory"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$fj" | head -1)
        [[ -n "$fd" && -d "$root/$fd" ]] && { printf '%s' "$fd"; return 0; }
    fi

    die "пакет не определён: ветка не трогает specs/, feature.json пуст или указывает в никуда — передай --package specs/NNN-<slug>"
}

# The spec's `## Clarifications` section, to the next heading of level 2 or higher: the `### Session`
# headings /speckit-clarify writes stay inside it. Level 2 only, as the spec template defines it —
# a level-3 heading would end at its own first `### Session`. The revision, question and skip lines
# count only here: the same text elsewhere in spec.md is prose.
clarifications() {
    awk '
        /^## Clarifications/ { inside = 1; next }
        inside && /^##? / { inside = 0 }
        inside { print }
    ' "$1"
}

ledger_path() { printf '%s/%s/gates.md' "$1" "$2"; }

# Pipes inside a cell are written as `\|` (markdown's own escape), so cells are split by hand.
escape_cell() { printf '%s' "$1" | sed 's/|/\\|/g'; }

# Last recorded run of one gate: "<sha>|<date>|<outcome>" or empty.
ledger_lookup() {
    local file="$1" gate="$2"
    [[ -f "$file" ]] || return 0
    awk -v g="$gate" '
        /^\|/ {
            line = $0; gsub(/\\\|/, "\001", line)
            split(line, c, "|")
            for (i = 2; i <= 5; i++) gsub(/^[ \t]+|[ \t]+$/, "", c[i])
            if (c[2] == g) { o = c[5]; gsub(/\001/, "|", o); last = c[3] "|" c[4] "|" o }
        }
        END { if (last) print last }
    ' "$file"
}

# Commits since the recorded sha, not counting ones that touch only this package's gates.md:
# committing the ledger row itself must not make the row stale.
commits_since() {
    local root="$1" sha="$2" pkg="$3"
    git -C "$root" rev-parse --verify --quiet "$sha^{commit}" >/dev/null || { printf 'unknown'; return 0; }
    git -C "$root" rev-list --count "$sha..HEAD" -- . ":(exclude)$pkg/gates.md" 2>/dev/null || printf 'unknown'
}

# --- status -----------------------------------------------------------------

cmd_status() {
    local root base pkg dir
    root=$(repo_root); base=$(detect_base)
    pkg=$(resolve_package "$root" "$base" "${OPT_PACKAGE:-}")
    dir="$root/$pkg"

    local ledger; ledger=$(ledger_path "$root" "$pkg")
    local spec="$dir/spec.md" plan="$dir/plan.md" tasks="$dir/tasks.md"
    local rc=0 next="" impl_state="" clar=""
    # Captured once, then searched with here-strings: `awk | grep -q` under pipefail fails whenever
    # grep stops reading before awk has written everything.
    [[ -f "$spec" ]] && clar=$(clarifications "$spec")

    printf 'Пакет: %s\n' "$pkg"
    printf 'База:  %s\n' "${base:-—}"
    [[ -f "$ledger" ]] || printf 'Ledger: нет (%s/gates.md ещё не заводился)\n' "$pkg"
    printf '\n'

    local g state detail sha date outcome behind rec info
    for g in "${GATES_ORDER[@]}"; do
        state="?"; detail=""; info=0
        case "$g" in
        specify)
            if [[ -f "$spec" ]]; then state="OK"; else state="MISSING"; detail="нет spec.md"; fi ;;
        revision)
            local rev created
            rev=$(sed -n 's/^- Revision \([0-9]\{4\}-[0-9]\{2\}-[0-9]\{2\}\).*/\1/p' <<<"$clar" | tail -1)
            created=$( [[ -f "$spec" ]] && sed -n 's/^\*\*Created\*\*:[[:space:]]*\([0-9]\{4\}-[0-9]\{2\}-[0-9]\{2\}\).*/\1/p' "$spec" | head -1 || true)
            if [[ ! -f "$spec" ]]; then state="MISSING"; detail="нет spec.md"
            elif [[ -n "$rev" ]]; then state="OK"; detail="- Revision $rev"
            elif [[ -z "$created" ]]; then
                # Per package, not per gate as converge and retire: the same gate is scored on a newer one.
                info=1; state="MISSING"; detail="в spec.md нет **Created** — пакет старше gate ревизии ($REVISION_SINCE)"
            elif ! [[ "$created" > "$REVISION_SINCE" ]]; then
                info=1; state="MISSING"; detail="пакет создан не позже gate ревизии (**Created** $created ≤ $REVISION_SINCE)"
            else state="MISSING"; detail="в ## Clarifications нет строки - Revision YYYY-MM-DD"; fi ;;
        clarify)
            if [[ ! -f "$spec" ]]; then state="MISSING"; detail="нет spec.md"
            elif ! grep -qE '^## Clarifications' "$spec"; then state="MISSING"; detail="в spec.md нет секции ## Clarifications (заголовок уровня 2, как в шаблоне spec)"
            # The revision writes into this section too, so the heading alone no longer proves a clarify run.
            elif grep -qE '^- (Q:|Skipped [0-9]{4}-[0-9]{2}-[0-9]{2})' <<<"$clar"; then state="OK"
            else state="MISSING"; detail="в ## Clarifications нет ни - Q:, ни - Skipped YYYY-MM-DD: — строка ревизии вопросов не заменяет"; fi ;;
        plan)
            if [[ -f "$plan" ]]; then state="OK"; else state="MISSING"; detail="нет plan.md"; fi ;;
        checklist)
            if compgen -G "$dir/checklists/*.md" >/dev/null; then
                local open; open=$(cat "$dir"/checklists/*.md 2>/dev/null | grep -cE '^[[:space:]]*- \[ \]' || true)
                if [[ "$open" -gt 0 ]]; then state="OPEN"; detail="$open незакрытых пунктов"; else state="OK"; fi
            else state="MISSING"; detail="нет checklists/"; fi ;;
        tasks)
            if [[ -f "$tasks" ]]; then state="OK"; else state="MISSING"; detail="нет tasks.md"; fi ;;
        implement)
            if [[ ! -f "$tasks" ]]; then state="MISSING"; detail="нет tasks.md"
            elif grep -qE '^## Session Map' "$tasks"; then
                # /orchestrate-plan run: the Session Map is authoritative over task boxes, which
                # stay open on skipped steps by design and were never ticked in older packages.
                # The one exception is tasks a converge appended after the map closed.
                local pend conv
                pend=$(awk '/^## Session Map/{f=1;next} /^## /{f=0} f && /^- \[ \]/{c++} END{print c+0}' "$tasks")
                conv=$(awk '/^## Phase [0-9]+: Convergence/{f=1;next} /^## /{f=0} f && /^[[:space:]]*- \[ \]/{c++} END{print c+0}' "$tasks")
                if [[ "$pend" -gt 0 ]]; then state="OPEN"; detail="$pend сессий не закрыто"
                elif [[ "$conv" -gt 0 ]]; then state="OPEN"; detail="Session Map закрыт, но в Phase Convergence $conv незакрытых задач"
                else state="OK"; fi
            else
                # /speckit-implement run: it ticks the task checkboxes as it goes.
                local done_n open_n
                done_n=$(grep -cE '^[[:space:]]*- \[[xX]\]' "$tasks" || true)
                open_n=$(grep -cE '^[[:space:]]*- \[ \]' "$tasks" || true)
                if [[ $((done_n + open_n)) -eq 0 ]]; then
                    state="UNKNOWN"; detail="ни Session Map, ни чекбоксов задач в tasks.md"
                elif [[ "$open_n" -eq 0 ]]; then
                    state="OK"; detail="по чекбоксам tasks.md: $done_n/$done_n"
                elif [[ "$done_n" -eq 0 ]]; then
                    # Zero ticks cannot tell "not started" from "built by hand, boxes never ticked".
                    state="UNKNOWN"; detail="по чекбоксам tasks.md: 0/$open_n — ни одна не отмечена; не начато или сделано без отметок, сверь с кодом (/speckit-converge)"
                else
                    state="OPEN"; detail="по чекбоксам tasks.md: $done_n/$((done_n + open_n)) — имплементация прервана"
                fi
            fi
            impl_state="$state" ;;
        analyze|converge)
            # converge fires on its own conditions; it is owed only after an interrupted implementation.
            [[ "$g" == converge && "$impl_state" != "OPEN" ]] && info=1
            rec=$(ledger_lookup "$ledger" "$g")
            if [[ -z "$rec" ]]; then
                if [[ "$g" == converge ]] && [[ -f "$tasks" ]] && grep -qE '^## Phase [0-9]+: Convergence' "$tasks"; then
                    state="OPEN"; detail="в tasks.md есть Phase Convergence, но в ledger записи нет"
                else
                    state="MISSING"; detail="ни разу не записан"
                fi
            else
                IFS='|' read -r sha date outcome <<<"$rec"
                behind=$(commits_since "$root" "$sha" "$pkg")
                if [[ "$behind" == "unknown" ]]; then
                    state="UNKNOWN"; detail="commit $sha не найден в этой копии"
                elif [[ "$behind" -eq 0 ]]; then
                    state="OK"; detail="$outcome, $date, $sha"
                else
                    state="STALE"; detail="$outcome на $sha ($date), с тех пор commit: $behind"
                fi
            fi ;;
        retire)
            info=1
            local rnum rstate; rnum=$(pkg_number "$pkg")
            rstate=$(retire_state "$root" "$rnum")
            if [[ -n "$rstate" ]]; then state="OK"; detail="в specs/RETIRED.md: $rstate"
            elif [[ -n "$rnum" ]]; then state="MISSING"; detail="не растворён — после merge: /speckit-retire $rnum"
            else state="UNKNOWN"; detail="номер пакета не читается из имени каталога"; fi ;;
        esac

        if [[ "$info" -eq 1 ]]; then
            printf 'gate:%-10s status:%-8s %s\n' "$g" "INFO" "[$state] ${detail}"
            continue
        fi
        printf 'gate:%-10s status:%-8s %s\n' "$g" "$state" "$detail"
        if [[ "$state" != "OK" ]]; then
            rc=1
            [[ -z "$next" ]] && next="$g"
        fi
    done

    printf '\n'
    if [[ -z "$next" ]]; then
        printf 'Все gate свежие на HEAD.\n'
    else
        printf 'Первый незакрытый: %s → %s\n' "$next" "$(next_command "$next" "$pkg" "$tasks")"
    fi
    return $rc
}

# plan-meta first appears at /plan-fix (~/.claude/rules/spec-kit.md §Spec Kit command set), so its presence
# is what tells a reviewed tasks.md from raw /speckit-tasks output; the headings are /orchestrate-plan's to parse.
orchestrate_ready() { [[ -f "$1" ]] && grep -q '<!--[[:space:]]*plan-meta:' "$1"; }

next_command() {
    case "$1" in
        specify)   printf '/speckit-specify <описание>' ;;
        revision)
            # With a package argument the revision writes its line into that package's spec.
            local num; num=$(pkg_number "$2")
            printf '/speckit-revision %s' "${num%%-*}" ;;
        clarify)   printf '/speckit-clarify' ;;
        plan)      printf '/speckit-plan <стек, ограничения>' ;;
        checklist) printf '/speckit-checklist <фокус> — и закрыть его пункты' ;;
        tasks)     printf '/speckit-tasks' ;;
        analyze)   printf '/speckit-analyze, затем /speckit-gates record analyze <clean|N findings>' ;;
        implement)
            if orchestrate_ready "$3"; then
                # /speckit-implement refuses a tasks.md carrying plan-meta, so it is no alternative here.
                printf '/orchestrate-plan %s/tasks.md' "$2"
            else
                printf '/plan %s/tasks.md → /plan-fix → /orchestrate-plan %s/tasks.md; feature на одну-две сессии — /speckit-implement без них' "$2" "$2"
            fi ;;
        converge)  printf '/speckit-converge, затем /speckit-gates record converge <converged|N tasks appended>' ;;
    esac
}

# --- record -----------------------------------------------------------------

cmd_record() {
    local gate="$1" outcome="$2"
    local ok=0 g
    for g in "${LEDGER_GATES[@]}"; do [[ "$g" == "$gate" ]] && ok=1; done
    [[ "$ok" -eq 1 ]] || die "в ledger пишутся только: ${LEDGER_GATES[*]} (у остальных gate есть след в файлах пакета)"
    [[ -n "$outcome" ]] || die "нужен outcome, например: clean / converged / 3 tasks appended"

    local root base pkg ledger sha date
    root=$(repo_root); base=$(detect_base)
    pkg=$(resolve_package "$root" "$base" "${OPT_PACKAGE:-}")
    ledger=$(ledger_path "$root" "$pkg")
    # The row claims "checked at <sha>": with package edits still uncommitted the run checked a state
    # no sha names, and committing them later together with the row makes it STALE at once.
    if [[ -z "$OPT_COMMIT" ]]; then
        local dirty
        # A failed status has empty output too; reading that as "clean" would stamp an unchecked state.
        dirty=$(git -C "$root" status --porcelain -- "$pkg" ":(exclude)$pkg/gates.md") \
            || die "git status по $pkg не отработал — не проверить, есть ли незакоммиченные правки; строка не записана"
        [[ -z "$dirty" ]] || die "в $pkg есть незакоммиченные правки — сначала commit артефактов, которые проверял $gate, потом record, потом commit одного gates.md:
$dirty"
    fi
    sha=$(git -C "$root" rev-parse --short "${OPT_COMMIT:-HEAD}")
    date=$(date +%F)

    if [[ ! -f "$ledger" ]]; then
        cat >"$ledger" <<EOF
# Gates — $pkg

Прогоны gate Spec Kit по этому пакету. Пишет \`/speckit-gates record\`; свежесть считается
в commit от записанного sha до HEAD, поэтому строку не правят руками — дописывают новую.

| gate | commit | date | outcome | note |
|---|---|---|---|---|
EOF
    fi
    printf '| %s | %s | %s | %s | %s |\n' "$gate" "$sha" "$date" \
        "$(escape_cell "$outcome")" "$(escape_cell "${OPT_NOTE:-}")" >>"$ledger"
    printf 'Записано: %s | %s | %s | %s → %s\n' "$gate" "$sha" "$date" "$outcome" "$ledger"
}

# --- args -------------------------------------------------------------------

OPT_PACKAGE=""; OPT_NOTE=""; OPT_COMMIT=""; OPT_BASE=""
CMD="${1:-status}"; [[ $# -gt 0 ]] && shift || true
POSITIONAL=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --package) OPT_PACKAGE="${2:-}"; shift 2 ;;
        --note)    OPT_NOTE="${2:-}"; shift 2 ;;
        --commit)  OPT_COMMIT="${2:-}"; shift 2 ;;
        --base)    OPT_BASE="${2:-}"; shift 2 ;;
        --*)       die "неизвестный флаг: $1" ;;
        *)         POSITIONAL+=("$1"); shift ;;
    esac
done

case "$CMD" in
    status) cmd_status ;;
    record) cmd_record "${POSITIONAL[0]:-}" "${POSITIONAL[*]:1}" ;;
    *)      die "команды: status | record <gate> <outcome>" ;;
esac
