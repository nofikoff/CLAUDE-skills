#!/usr/bin/env bash
# Contract check for the /review2 + /review2-full skill pair.
#
# The report is parsed programmatically by orchestrate-plan (Phase 3 R2 reads the
# summary table, the [security] label, the receipt and the "no changes" and refusal
# literals) and by review-fix, and the two skills cite each other's checklist items
# by number. The report's markup and literals live in review_run.py (it renders every
# report), the role sections in roles.json; the skills name them in prose. All of it
# is plain strings spread over several files — this script is what turns a silent
# rename into a loud failure.
# The routing group does the same for the subagent-routing contract, whose
# literals span agents/ and every dispatching skill (docs/subagent-routing.md),
# and the plan-format group for the plan/orchestrate-plan literals, which have no checker of their own.
# Run it after editing any file of the pair, the renderer, an agent, or a dispatch line.

set -uo pipefail

ROOT="${HOME}/.claude/skills"
QUICK="${ROOT}/review2/SKILL.md"
FULL="${ROOT}/review2-full/SKILL.md"
COMMON="${ROOT}/review2/references/common.md"
CHECKLISTS="${ROOT}/review2/references/checklists.md"
VERIFY="${ROOT}/review2/references/verify.md"
REPORT="${ROOT}/review2/references/report.md"
HYP="${ROOT}/review2/references/hypotheses.md"
RUN="${ROOT}/review2/scripts/review_run.py"
ROLES="${ROOT}/review2/scripts/roles.json"
ORCH="${ROOT}/orchestrate-plan/SKILL.md"
REVIEWFIX="${ROOT}/review-fix/SKILL.md"
PLANFIX="${ROOT}/plan-fix/SKILL.md"
PLAN="${ROOT}/plan/SKILL.md"
PLANFORMAT="${ROOT}/orchestrate-plan/references/plan-format.md"
AGENTS="${HOME}/.claude/agents"
ROUTING="${HOME}/.claude/docs/subagent-routing.md"

fails=0
checks=0

have() { # have <file> <fixed-string> <what>
  checks=$((checks + 1))
  if [[ ! -f "$1" ]]; then
    printf 'FAIL  %-58s missing file: %s\n' "$3" "$1"
    fails=$((fails + 1))
    return
  fi
  if grep -Fq -- "$2" "$1"; then
    printf 'ok    %s\n' "$3"
  else
    printf 'FAIL  %-58s not found in %s\n' "$3" "${1#"$ROOT"/}"
    fails=$((fails + 1))
  fi
}

# The mirror of have(): a string that must live in exactly one file. The pair's
# whole design is "one canonical home, pointers from the rest", and a copy pasted
# back into a SKILL.md is invisible until the two versions disagree.
lacks() { # lacks <file> <fixed-string> <what>
  checks=$((checks + 1))
  if [[ ! -f "$1" ]]; then
    printf 'FAIL  %-58s missing file: %s\n' "$3" "$1"
    fails=$((fails + 1))
    return
  fi
  if grep -Fq -- "$2" "$1"; then
    printf 'FAIL  %-58s found in %s\n' "$3" "${1#"$ROOT"/}"
    fails=$((fails + 1))
  else
    printf 'ok    %s\n' "$3"
  fi
}

# A tool declared in the frontmatter's allowed-tools line, not merely mentioned in the body.
declares() { # declares <file> <tool> <what>
  checks=$((checks + 1))
  if awk 'NR==1 && $0!="---"{exit 1} NR>1 && $0=="---"{exit 1} /^allowed-tools:/{print; exit}' "$1" 2>/dev/null \
      | tr -s ', ' '\n' | grep -Fxq -- "$2"; then
    printf 'ok    %s\n' "$3"
  else
    printf 'FAIL  %-58s not in allowed-tools of %s\n' "$3" "${1#"$ROOT"/}"
    fails=$((fails + 1))
  fi
}

# Every copy of the base-branch order in a file, one per line, as space-separated refs. A copy starts
# at `origin/staging` and runs while ref tokens follow; a quoted shell expression and "origin/HEAD's
# branch" both stand for origin/HEAD, so a `for` list and a prose list compare alike. In
# speckit-retire's common.sh only the body of default_base counts: that is the canonical order.
base_orders() { # base_orders <file>
  python3 - "$1" <<'PY'
import re, sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
if path.endswith("speckit-retire/scripts/common.sh"):
    m = re.search(r"^default_base\(\) \{\n(.*?)^\}", text, re.S | re.M)
    text = m.group(1) if m else ""
text = re.sub(r"\\\n", " ", text).replace("\n", " ")
tok = re.compile(r"\s*(?:[,`→]\s*)*(?:\"(?P<q>[^\"]*)\"|(?P<w>origin/HEAD's branch|[\w/-]+))")
for start in re.finditer(r"origin/staging", text):
    pos, order = start.start(), []
    while True:
        t = tok.match(text, pos)
        if not t:
            break
        w = t.group("w")
        order.append("origin/HEAD" if t.group("q") is not None or w == "origin/HEAD's branch" else w)
        pos = t.end()
    print(" ".join(order))
PY
}

same_base_order() { # same_base_order <canonical order> <file> <what>
  local copies line
  checks=$((checks + 1))
  if [[ ! -f "$2" ]]; then
    printf 'FAIL  %-58s missing file: %s\n' "$3" "$2"
    fails=$((fails + 1))
    return
  fi
  copies="$(base_orders "$2")"
  if [[ -z "$copies" ]]; then
    printf 'FAIL  %-58s no copy of the base order in %s\n' "$3" "${2#"$ROOT"/}"
    fails=$((fails + 1))
    return
  fi
  while IFS= read -r line; do
    if [[ "$line" != "$1" ]]; then
      printf 'FAIL  %-58s %s has "%s", default_base has "%s"\n' "$3" "${2#"$ROOT"/}" "$line" "$1"
      fails=$((fails + 1))
      return
    fi
  done <<<"$copies"
  printf 'ok    %s\n' "$3"
}

echo "== files =="
for f in "$QUICK" "$FULL" "$COMMON" "$CHECKLISTS" "$VERIFY" "$REPORT" "$HYP" "$RUN" "$ROLES" "$ORCH" "$REVIEWFIX"; do
  checks=$((checks + 1))
  if [[ -f "$f" ]]; then
    printf 'ok    %s\n' "${f#"$ROOT"/}"
  else
    printf 'FAIL  missing %s\n' "$f"
    fails=$((fails + 1))
  fi
done
checks=$((checks + 1))
if python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$ROLES" 2>/dev/null; then
  printf 'ok    %s\n' 'roles.json parses'
else
  printf 'FAIL  %s\n' 'roles.json does not parse as JSON'
  fails=$((fails + 1))
fi

echo
echo "== parsed by orchestrate-plan (rendered by review_run.py) =="
have "$RUN"    '"Сводная таблица"'            'summary table section name'
have "$RUN"    '"Критические проблемы"'       'critical section name'
have "$RUN"    '| # | File | Issue | Agent | Confidence | Criticality | Fix |' 'summary table columns (deep/final)'
have "$RUN"    '| # | File | Issue | Criticality | Fix |' 'summary table columns (quick)'
have "$RUN"    'RECEIPT_PREFIX = "Отчёт:"'    'receipt path literal (renderer)'
have "$RUN"    '"Сборка отчёта отклонена:"'   'render refusal literal (renderer)'
have "$RUN"    'TAG_ORDER = ("security", "contract", "semantics", "disputed", "fix-unconfirmed"' 'Issue-cell labels'
have "$REPORT" 'Нет изменений для review'     'empty-diff literal (report.md)'
have "$COMMON" 'Нет изменений для review'     'empty-diff literal (common.md)'
have "$QUICK"  'Нет изменений для review'     'empty-diff literal (quick)'
have "$FULL"   'Нет изменений для review'     'empty-diff literal (full)'
have "$REPORT" 'Отчёт:'                       'receipt path literal (report.md)'
have "$REPORT" 'Сборка отчёта отклонена:'     'refusal literal relayed by the skills (report.md)'
have "$ORCH"   'Отчёт:'                       'receipt path literal (orchestrate-plan)'
have "$ORCH"   'Сводная таблица'              'orchestrate-plan reads summary table'
have "$ORCH"   'Нет изменений для review'     'empty-diff literal (orchestrate-plan)'
have "$ORCH"   'Сборка отчёта отклонена:'     'orchestrate-plan: refusal line read from chat'
have "$ORCH"   'REVIEW_RENDER_FAILED'         'orchestrate-plan: refused render blocks'
have "$ORCH"   'SECURITY_FINDING'             'orchestrate-plan: security stop'
have "$ORCH"   '`[security]`'                 'orchestrate-plan: reads the security label'
have "$ORCH"   'security_stop_attempt'        'orchestrate-plan: stop covers one report'
have "$ORCH"   '<scope> prev <state.last_review_report>' 'orchestrate-plan: R1 passes the previous report'
have "$ORCH"   'since <state.base_sha>'       'orchestrate-plan: R1 reviews the run'"'"'s range, not the whole branch'
have "$ORCH"   '[semantics] or [fix-unconfirmed]' 'orchestrate-plan: review-fix prompt demands a runtime test'

echo
echo "== contract seam (common.md §Contract sibling) =="
SEAM="${ROOT}/review2/scripts/contract_seam.py"
have "$RUN"       'SEC_SIBLING = "Для соседнего репо"'  'sibling section literal (renderer)'
have "$RUN"       'CONTRACT_LINE = "Шов:"'               'seam receipt literal (renderer)'
have "$SEAM"      'MARKER = "**Contract sibling:**"'     'declaration marker (pairing module)'
have "$SEAM"      'SIDES = ("here", "sibling", "unknown")' 'fix_side words (pairing module)'
have "$REPORT"    'Для соседнего репо'                   'sibling section out of the table (report.md)'
have "$REPORT"    '`Шов:`'                               'seam receipt line (report.md)'
have "$HYP"       'Для соседнего репо'                   'sibling routing (hypotheses.md)'
have "$HYP"       '`source: contract:<METHOD /path>`'    'seam hypothesis source (hypotheses.md)'
have "$HYP"       'fix_side'                             'checker sets the fix side (hypotheses.md)'
have "$ORCH"      'Для соседнего репо'                   'orchestrate-plan: security stop on sibling blocks'
have "$REVIEWFIX" 'Для соседнего репо'                   'review-fix: sibling blocks out of scope'
have "$COMMON"    '**Contract sibling:**'                'declaration line (common.md, canonical)'
have "$VERIFY"    'A target with `sibling_files` crosses into the sibling repository' 'skeptic reads the sibling (verify.md)'
have "$QUICK"     'at most 4 `contract:` hypotheses'     'quick: seam ceiling'
have "$FULL"      'at most 8 `contract:` hypotheses'     'deep: seam ceiling'
lacks "$QUICK"    'default_base'                         'pairing rules stay in common.md (quick)'
lacks "$FULL"     'default_base'                         'pairing rules stay in common.md (full)'

echo
echo "== report sections (rendered by review_run.py) =="
for s in 'Что реализовано' 'Что сделано хорошо' 'Улучшения' 'Гипотезы' \
         'Знания без дома' 'Расхождение с документацией' 'Что здесь НЕ проблема' \
         'Edge Cases для тестов' 'Покрытие' 'Sanity Check'; do
  have "$RUN" "\"$s\"" "section $s"
done
have "$RUN" 'tooling не запускался' 'coverage-line literal'
have "$RUN" 'Раунд один, сходимость не доказана.' 'coverage: one round, convergence not proven'
have "$RUN" 'Состояние на коммите `' 'header SHA line'
# A finder writes this field from the prompt and render reads it; a rename on one side hides the gap in silence.
have "$FULL"   '"uncovered": ['               'full: the finder envelope names what it left out'
have "$RUN"    'env.get("uncovered")'         'review_run.py reads what a finder left out'
have "$REPORT" '`uncovered`'                  'report.md names the uncovered field'
have "$RUN"    'SEC_PRE_EXISTING = "Старые ошибки вне diff"' 'pre-existing defects: section literal (renderer)'
have "$RUN"    'env.get("pre_existing")'      'review_run.py reads the pre-existing defects'
for f in "$QUICK" "$FULL" "$HYP"; do
  have "$f" '"pre_existing": [{"site": "app/Old.php:42"' "${f#"$ROOT"/}: the envelope carries pre-existing defects"
done
have "$COMMON" '`pre_existing`'               'common.md: what the field admits (canonical home)'
for f in "$COMMON" "$REPORT" "$REVIEWFIX" "$ORCH"; do
  have "$f" 'Старые ошибки вне diff' "${f#"$ROOT"/}: pre-existing defects stay out of the fix loop"
done
have "$ORCH"   'state.pre_existing'           'orchestrate-plan: the finale names them'
have "$FULL"   '4. **Self-check** (mandatory)' 'final: the self-check runs before the skeptics'
have "$COMMON" 'Рабочее дерево чистое' 'auto-fallback announcement'

echo
echo "== mode-specific sections (roles.json for role sections, review_run.py for the rest) =="
for s in 'Тихие ошибки' 'Волновой эффект (вне diff)' 'Контракты компонентов' 'Покрытие тестами' \
         'Границы слоёв' 'Дизайн API' 'Стоимость изменений' 'Упрощения' 'Доменная модель' \
         'Отказоустойчивость и наблюдаемость'; do
  have "$ROLES" "\"$s\"" "section $s"
done
have "$RUN" '"Архитектурный контракт"' 'section Архитектурный контракт'
have "$RUN" '"Спорные предложения (DEBATE)"' 'section Спорные предложения (DEBATE)'
# «Снято скептиком» was replaced by «Что здесь НЕ проблема» in every mode; a copy creeping back splits the contract.
for f in "$QUICK" "$FULL" "$REPORT" "$VERIFY" "$ORCH" "$REVIEWFIX" "$RUN"; do
  lacks "$f" 'Снято скептиком' "${f#"$ROOT"/}: retired section name gone"
done
have "$REPORT"    'Что здесь НЕ проблема' 'report.md names the not-a-problem section'
have "$VERIFY"    'Что здесь НЕ проблема' 'verify.md: REFUTED demotes into it'
have "$ORCH"      'Что здесь НЕ проблема' 'orchestrate-plan: refuted findings are not in the fix block'
have "$REVIEWFIX" 'Что здесь НЕ проблема' 'review-fix excludes refuted findings (CLAUDE.md relies on it)'
have "$REVIEWFIX" 'Покрытие'              'review-fix excludes coverage'
have "$REVIEWFIX" 'Гипотезы'              'review-fix excludes hypotheses outside the table'
have "$REVIEWFIX" 'Как перепроверить'     'review-fix: runtime regression test for [semantics]'
# ADR-057: agents write the third key's fields from hypotheses.md and render reads them; a rename on one side
# silently turns the author-decision path off. Bare `decided` is no guard — it already matches unrelated prose.
have "$HYP"  '`decided: "path:line"`'        'hypotheses.md: reader points at the author decision'
have "$HYP"  '`decision_confirmed: true`'    'hypotheses.md: checker confirms the author decision'
have "$RUN"  '"decided"'                     'review_run.py reads the decided field'
have "$RUN"  '"decision_confirmed"'          'review_run.py reads the decision_confirmed field'
have "$RUN"  'закрыто решением автора'       'review_run.py: closing note literal'
have "$ORCH" 'закрыто решением автора'       'orchestrate-plan: R2 names where a closed hypothesis goes'
have "$REPORT" '## What stays out of «Сводная таблица»' 'out-of-table rule (canonical home, cited as a §)'
have "$HYP"    '### Limits'                             'hypothesis ceilings (canonical home, cited as a §)'
have "$RUN"    'THRESHOLDS = {'                         'confidence bars (canonical home)'
have "$RUN"    'Срезано порогом confidence:'            'coverage names what the bars cut'
for f in "$FULL" "$REPORT"; do
  have "$f" '`THRESHOLDS`' "${f#"$ROOT"/}: points at the confidence bars"
done
have "$VERIFY" '`UNVERIFIABLE_CAP`'                     'verify.md: points at the cap of an UNVERIFIABLE'
have "$VERIFY" '`UNCONFIRMED_CAP`'                      'verify.md: points at the cap of an unanswered question'
lacks "$FULL"   '| >= '                                 'full: no second copy of the bars'
lacks "$VERIFY" '(≥'                                    'verify.md: no second copy of the bars'
have "$REPORT" 'Criticality levels (all modes'          'criticality levels (canonical home; checker and skeptic Grep it)'
have "$HYP"    'Grep `^Criticality levels`'             'checker grades by the levels of report.md'
have "$VERIFY" 'Grep `^Criticality levels`'             'skeptic grades by the levels of report.md'
have "$REVIEWFIX" 'adr-067-review-fix-edits-documents-when-bringing-mr-to-merge.md' 'review-fix: the one case it edits documents in'

echo
echo "== adversarial verify pass (canonical in verify.md, run by all modes) =="
have "$VERIFY" '## Adversarial verify pass' 'verify protocol heading (canonical home)'
have "$VERIFY" 'You are a skeptic.' 'skeptic prompt (canonical home)'
have "$VERIFY" '## Clarification phase' 'clarification phase (canonical home)'
have "$VERIFY" 'every BROKEN verdict' 'skeptic also attacks BROKEN hypotheses'
lacks "$COMMON" 'You are a skeptic.' 'skeptic prompt left common.md with the pass'
lacks "$COMMON" '### When to ask' 'clarification phase left common.md too'
lacks "$QUICK" 'You are a skeptic.' 'skeptic prompt not copied into quick'
lacks "$FULL"  'You are a skeptic.' 'skeptic prompt not copied into full'
lacks "$FULL"  'REFUTED drops the finding entirely' 'deep no longer deletes refuted findings'
lacks "$VERIFY" 'twelve finders cross-check each other' 'retired corroboration argument'
have "$QUICK" 'Adversarial verify' 'quick runs the verify pass'
have "$FULL"  'Adversarial verify' 'full runs the verify pass'
have "$RUN"   'Верификация: не потребовалась' 'verify sanity line when nothing to verify'
have "$RUN"   'Отброшено как hypothetical-future' 'final sanity line'
have "$QUICK"  'рекомендую /review2-full deep' 'quick escalation line'
have "$FULL"   'сокращённый набор агентов' 'floor-rule coverage line'

echo
echo "== hypotheses (canonical in hypotheses.md) =="
have "$HYP"   '## Extraction rules'      'extraction rules (canonical home)'
have "$HYP"   '## Checker prompt'        'checker prompt (canonical home)'
have "$HYP"   '## Extractor prompt'      'extractor prompt (canonical home)'
lacks "$QUICK" 'You check review hypotheses.' 'checker prompt not copied into quick'
lacks "$FULL"  'You check review hypotheses.' 'checker prompt not copied into full'
have "$QUICK" 'hypotheses.md §Extraction rules' 'quick reader extracts per hypotheses.md'

echo
echo "== run data (review_run.py init / shard / check / render) =="
have "$COMMON" '`prev <path>`'              'prev token (canonical in common.md)'
have "$COMMON" 'review_run.py init'         'init after the empty-diff gate'
have "$COMMON" 'Test roots'                 'digest carries the test roots'
have "$COMMON" 'review_run.py shard'        'module groups cut by the script'
have "$REPORT" 'review_run.py render'       'render and the receipt (report.md)'
have "$REPORT" '`decisions.json`'           'decisions.json shape (canonical in report.md)'
have "$FULL"   'review_run.py shard'        'full cuts groups with shard'
have "$FULL"   'review_run.py envelope --report' 'full copies agent envelopes by script'
have "$QUICK"  'reader-1.json'              'quick saves the reader envelope'
lacks "$REPORT" '| # | File | Issue |'      'table markup lives in the renderer only'

echo
echo "== what quick keeps out of the dispatching session (docs/subagent-routing.md §Measurements) =="
have "$COMMON" '**Who builds it, and why that differs by mode.**' 'pre-flight names its owner per mode'
have "$QUICK"  'build it yourself before the pass'                'quick hands the digest to the reader'
have "$COMMON" '9. **Classes of findings switched off**'          'common.md: the digest carries what the author switched off'
have "$QUICK"  'Classes of findings the author switched off: {common.md §Project contract item 9' 'quick passes it to the reader, which never loads the rules'
have "$HYP"    '`common.md` §Project contract item 9'             'hypotheses.md: extraction skips a switched-off class'
have "$QUICK"  '"digest": "the ≤40-line project contract'         'the envelope carries the digest back'
have "$QUICK"  '**Assembled, not re-checked.**'                   'quick does not re-verify the envelope'
lacks "$QUICK" 'Then run the pre-flight.'                         'quick no longer runs the pre-flight itself'

echo
echo "== checklist item numbering (cited as addresses) =="
have "$CHECKLISTS" '## 5. Comment hygiene'                 'item 5 heading'
have "$CHECKLISTS" '## 6. Test quality'                    'item 6 heading'
have "$CHECKLISTS" '## 7. Knowledge capture & docs value'  'item 7 heading'
have "$CHECKLISTS" '### 7a.'                               'item 7a heading'
have "$CHECKLISTS" '### 7b.'                               'item 7b heading'
have "$CHECKLISTS" '### 7c.'                               'item 7c heading'
have "$CHECKLISTS" '## 8. Orphan declarations'             'item 8 heading'
have "$COMMON"     '8. **Comment rules**'                  'common.md: the digest carries §Code Comments for item 5'
have "$CHECKLISTS" '§Project contract item 8'              'item 5 takes the comment rules from the digest'
lacks "$CHECKLISTS" 'Read `~/.claude/CLAUDE.md`'           'item 5 never sends an agent to the whole global CLAUDE.md'

echo
echo "== wiring =="
declares "$QUICK" 'AskUserQuestion' 'quick declares AskUserQuestion'
declares "$FULL"  'AskUserQuestion' 'full declares AskUserQuestion'
declares "$QUICK" 'Agent' 'quick declares Agent (reader, checkers, skeptics)'
declares "$FULL"  'Agent' 'full declares Agent (extractor, finders, checkers, skeptics)'
# /review2-full stays user-invoked (disable-model-invocation); quick names the command instead of calling it.
have  "$FULL"  'disable-model-invocation: true'   'full is user-invoked only'
have  "$QUICK" '/review2-full <the arguments verbatim>' 'quick names the full command'
lacks "$QUICK" 'Skill("review2-full"'             'quick does not invoke full through Skill'
for f in common checklists verify report hypotheses; do
  have "$QUICK" "references/${f}.md" "quick points at ${f}.md"
  have "$FULL"  "references/${f}.md" "full points at ${f}.md"
done

echo
echo "== subagent routing (canonical in docs/subagent-routing.md) =="
checks=$((checks + 1))
if [[ -f "$ROUTING" ]]; then
  printf 'ok    %s\n' 'routing file exists'
else
  printf 'FAIL  missing %s\n' "$ROUTING"
  fails=$((fails + 1))
fi
# Checks below reach past the review pair (implementer, verifier, orchestrate-plan); they live here because the routing contract has no checker of its own.
for a in reviewer verifier; do
  have  "${AGENTS}/${a}.md" 'omitClaudeMd: true'     "${a}: omits the CLAUDE.md chain"
  have  "${AGENTS}/${a}.md" 'maxTurns: 300'          "${a}: turn bound"
  have  "${AGENTS}/${a}.md" 'effort: high'           "${a}: effort"
  lacks "${AGENTS}/${a}.md" 'You implement a BUNDLE' "${a}: implementer body not copied in"
done
have "${AGENTS}/implementer.md" 'model: opus'   'implementer: frontmatter model stays opus'
have "${AGENTS}/implementer.md" 'effort: xhigh' 'implementer: effort'
have "${AGENTS}/implementer.md" 'tools: Read, Write, Edit, Bash, Glob, Grep' 'implementer: tools'
for f in "$ORCH" "$QUICK" "$COMMON" "$FULL" "$PLANFIX" "$PLAN"; do
  have "$f" 'docs/subagent-routing.md' "${f#"$ROOT"/} cites the routing file"
done
have  "$ROUTING" 'review2/scripts/roles.json'               'routing: review rows point at roles.json'
have  "$QUICK"  'subagent_type="reviewer", model="sonnet"' 'quick: reader on reviewer/sonnet'
have  "$FULL"   'subagent_type="reviewer"'                 'full: finders on reviewer'
have  "$FULL"   '«Waiting on the skeptics»'                'full cites the skeptic wait heading'
have  "$VERIFY" 'subagent_type="reviewer", model="opus"'   'skeptics on reviewer/opus'
have  "$HYP"    'subagent_type="reviewer", model="opus"'   'checkers on reviewer/opus'
have  "$VERIFY" '### Waiting on the skeptics'              'skeptic wait heading'
# Regression guards: the verify protocol moved from common.md to verify.md, so both are watched.
for f in "$COMMON" "$VERIFY"; do
  lacks "$f" 'session model**, never a cheaper one' "${f#"$ROOT"/}: skeptic model set by routing, not session"
  lacks "$f" 'spawn one verifier agent'             "${f#"$ROOT"/}: skeptic not named after the verifier profile"
  lacks "$f" 'BEFORE verification (Step 4'          "${f#"$ROOT"/}: quick clarification runs after the reader"
done
have  "$ORCH"   'subagent_type="verifier"'                 'orchestrate-plan: verifier stages'
have  "$ORCH"   'model=<tier model>'                       'orchestrate-plan: implementer model by tier'
have  "$ORCH"   '`tier`'                                   'orchestrate-plan: tier plan-meta key'
have  "$ORCH"   'PLAN_META_INVALID'                        'orchestrate-plan: invalid tier blocks'
have  "$ORCH"   'kind=bundle agent='                       'orchestrate-plan: dispatch record'
lacks "$ORCH"   'model="opus",'                            'orchestrate-plan: no hard-coded implementer model'
for f in "$QUICK" "$VERIFY" "$FULL"; do
  have "$f" "Agent type 'reviewer' not found" "${f#"$ROOT"/}: reviewer fallback trigger"
done
have "$ORCH" "Agent type 'implementer' not found" 'orchestrate-plan: implementer fallback trigger'
have "$ORCH" "Agent type 'verifier' not found"    'orchestrate-plan: verifier fallback trigger'

echo
echo "== second finder: built-in /code-review in quick (ADR-031) =="
have     "$RUN"    'CR_LINE = "Второй finder:"'          'render: second-finder receipt literal'
have     "$REPORT" '`Второй finder:`'                   'report.md names the receipt line'
have     "$ROLES"  '"code-review"'                      'roles.json: code-review role'
have     "$QUICK"  'Skill("code-review", "high <target>")' 'quick dispatches the built-in at high'
have     "$QUICK"  '--code-review-contract'             'quick passes the contract flag to init'
have     "$COMMON" '--code-review-contract'             'common.md: init takes the contract flag'
have     "$RUN"    '"--code-review-contract"'           'review_run.py: init accepts the contract flag'
declares "$QUICK"  'Skill'                              'quick may call a skill'
for reason in 'нет триггера эскалации' 'повторный прогон с prev' \
              'скилл недоступен' 'агент не вернул результат' 'результат не разбирается'; do
  have "$REPORT" "${reason}" "report.md: code-review reason «${reason}»"
done
lacks    "$REPORT" 'scope не передаётся в /code-review' 'report.md: no skip reason without a fact (ADR-034)'

echo
echo "== counted escalation trigger (ADR-034) =="
have     "$RUN"    'а эскалация сработала'               'render: skip on escalation is refused'
have     "$RUN"    'а prev не передан явно'              'render: prev reason without an explicit prev is refused'
have     "$RUN"    'ESCALATION_HEAD = "Одного прохода мало для этого diff — рекомендую /review2-full deep"' 'render: built line keeps the escalation literal'
have     "$QUICK"  'escalation_auto'                     'quick: Step 2 takes the counted reasons'
have     "$QUICK"  'а эскалация сработала'               'quick: the code-review refusal is fixed in the run'
have     "$COMMON" 'source_files'                        'common.md: the tier reads init'"'"'s count'
have     "$FULL"   'source_files'                        'full: gates read init'"'"'s count'
have     "$REPORT" 'escalation_auto'                     'report.md: decisions.json names the counted field'
lacks    "$COMMON" 'tests and generated files excluded'  'common.md: no second definition of a source file'
have     "$QUICK"  'нет триггера эскалации'             'quick: skip reason without the trigger'
have     "$QUICK"  'результат не разбирается'           'quick: failure reason for an unparseable result'
have     "$HYP"    'code-review:CR<n>'                  'hypotheses.md: the code-review source'
lacks    "$FULL"   '--code-review-contract'             'full never claims the code-review contract'
have     "$RUN"    'CR_HYPOTHESIS_CAP = 10'             'render: code-review hypotheses have their own ceiling'
lacks    "$QUICK"  'Skill("code-review", "high <target> --max-findings' 'quick never overwrites the sticky --max-findings'

echo
echo "== widened hypotheses (ADR-070) =="
have "$QUICK"  '`spec_packages`'                        'quick: the spec condition comes from init'
have "$QUICK"  '12 in a'                                'quick: widened ceiling'
have "$QUICK"  'extractor-1.json'                       'quick: the widened run saves its extractor'
have "$HYP"    '`spec_packages`'                        'hypotheses.md: requirements come from the packages init named'
have "$HYP"    '**Quick variant:**'                     'hypotheses.md: extractor prompt without a digest'
have "$COMMON" '- `spec_packages`'                      'common.md: the field has its definition'
have "$RUN"    'WIDENED_CAP = HYPOTHESIS_CAP["deep"]'   'render: the widened ceiling is deep'"'"'s'
have "$RUN"    'WIDENED_LINE = "Гипотезы:"'             'render: receipt line of a widened run'
have "$REPORT" '`Гипотезы:` is a widened run'           'report.md: receipt line of a widened run'
have "$RUN"    'запусти extractor'                      'render refuses a widened run without its extractor'
have "$QUICK"  'запусти extractor'                      'quick: what to do on that refusal'
have "$RUN"    'отправь остальные checker'              'render refuses unsent requirement hypotheses'
have "$REPORT" 'отправь остальные checker'              'report.md: what both skills do on that refusal'
have "$RUN"    'EXTRACTOR_ID = "E"'                     'render: the prefix of a quick extractor'"'"'s ids'
have "$HYP"    'Number your hypotheses E1, E2'          'hypotheses.md: the quick extractor is told its prefix'
for f in "$QUICK" "$FULL"; do
  have "$f" '--hypothesis-contract'                     "${f#"$ROOT"/}: vouches for the floor at init"
done

echo
echo "== base detection: one order across skills (speckit-retire/scripts/common.sh default_base) =="
BASE_ORDER="$(base_orders "${ROOT}/speckit-retire/scripts/common.sh")"
checks=$((checks + 1))
if [[ "$BASE_ORDER" == origin/staging\ * && "$BASE_ORDER" != *$'\n'* ]]; then
  printf 'ok    %s\n' "default_base: one order to compare against ($BASE_ORDER)"
else
  printf 'FAIL  %-58s %s\n' 'default_base: one order to compare against' "not read from speckit-retire/scripts/common.sh: '${BASE_ORDER}'"
  fails=$((fails + 1))
fi
same_base_order "$BASE_ORDER" "$COMMON"                                'common.md: Scope snippet'
same_base_order "$BASE_ORDER" "${ROOT}/speckit-gates/scripts/gates.sh" 'speckit-gates: detect_base'
same_base_order "$BASE_ORDER" "${ROOT}/speckit-gates/SKILL.md"         'speckit-gates: --base default in prose'
same_base_order "$BASE_ORDER" "${ROOT}/roadmap/scripts/context.sh"     'roadmap: context.sh'
same_base_order "$BASE_ORDER" "${ROOT}/roadmap/SKILL.md"               'roadmap: Argument in prose'
same_base_order "$BASE_ORDER" "${ROOT}/pr-describe/SKILL.md"           'pr-describe: Context block and its prose'
same_base_order "$BASE_ORDER" "${ROOT}/speckit-retire/SKILL.md"        'speckit-retire: Integration branch row'
same_base_order "$BASE_ORDER" "$ORCH"                                  'orchestrate-plan: F1 <base>'
have "$COMMON" 'check-contract.sh'                                     'common.md: names the check that keeps the copies in sync'

echo "== plan/orchestrator formats (written by one skill, parsed by the other) =="
for f in "$PLAN" "$PLANFORMAT" "${ROOT}/orchestrate-plan/scripts/run_state.py"; do
  have "$f" 'packed-for' "${f#"$ROOT"/}: Session Map packing marker"
done
for f in "$PLAN" "$ORCH" "$PLANFORMAT"; do
  have  "$f" 'run_state.py pack' "${f#"$ROOT"/}: packing comes from the script"
  lacks "$f" '120 lines'         "${f#"$ROOT"/}: no second copy of the weight thresholds"
done
have "$ORCH" '--for bundle --target'   'orchestrate-plan: packs for the bundle window'
have "$ORCH" '--only <missing_from_map>' 'orchestrate-plan: extend_map packs through the script'
have "$PLAN" '--for session --target'  'plan: packs for the session window'
for f in "$PLAN" "$ORCH"; do
  have "$f" '**Completed steps:**' "${f#"$ROOT"/}: session-entry field"
done
have "$ORCH"                    'UNION ALLOWED PATHS' 'orchestrate-plan: bundle prompt write lease'
have "${AGENTS}/implementer.md" 'UNION ALLOWED PATHS' 'implementer: bundle prompt write lease'
have "$ORCH"                    'spec trailer: Spec: {NNN}' 'orchestrate-plan: package number for the Spec trailer'
have "$ORCH"                    'or `NNN-<slug>` when the number is shared' 'orchestrate-plan: shared number writes the slug (gates.sh G4)'
have "$ORCH"                    'Write every task you append in Russian' 'orchestrate-plan: converge prompt carries the artifact language'
have "${AGENTS}/implementer.md" "prompt's \`spec trailer:\` line" 'implementer: Spec trailer copied from the prompt'
have "$ORCH"                    'scripts/run_state.py status' 'orchestrate-plan: L1 asks the script, not the log'
have "$ORCH"                    'accept-drift'                'orchestrate-plan: drift has an exit without editing state'
have "$ORCH"                    'BASE_MISSING'                'orchestrate-plan: lost base stops the run'
have "$ORCH"                    'RUN_STATE_FAILED'            'orchestrate-plan: script failure stops the run'
have "$ORCH"                    'state.verified'              'orchestrate-plan: verdict bound to a commit'
have "$ORCH"                    'base: unverified'            'orchestrate-plan: bundle prompt carries an unverified base'
have "${AGENTS}/implementer.md" 'base: unverified'            'implementer: an unverified base runs the suite first'
have "$ORCH"                    'repairs: <step_id>'          'orchestrate-plan: verify reads a repair line'
have "${AGENTS}/implementer.md" 'repairs: <step_id>'          'implementer: names the step it repairs'
have "$ORCH"                    'test_full_scope'             'orchestrate-plan: reads the scope of the suite'
have "${AGENTS}/implementer.md" 'test_full_scope'             'implementer: reports the scope of the suite'
have "${AGENTS}/implementer.md" '`test_full_scope` (every envelope of either mode)' 'implementer: review-fix reports the scope too'
have "$ORCH"                    '`test_full_scope`, before any escalation' 'orchestrate-plan: R3 reads the scope of a review-fix'
have "$ORCH"                    '### F0. Full suite after a scoped review-fix' 'orchestrate-plan: a scoped review-fix gets a full suite before DONE'
have "$ORCH"                    '"claims": [{"n": 1'          'orchestrate-plan: verify answers on observations have a field'
have "$ORCH"                    'head_test_full'              'orchestrate-plan: prints a red HEAD'
have "$ORCH"                    'state.analyze_pending'       'orchestrate-plan: a refused analyze record survives into the resume'
have "${AGENTS}/implementer.md" 'head_test_full'              'implementer: runs the suite on HEAD after PARTIAL'

echo
if (( fails )); then
  echo "FAILED: ${fails} of ${checks} checks"
  exit 1
fi
echo "PASSED: ${checks} checks"
