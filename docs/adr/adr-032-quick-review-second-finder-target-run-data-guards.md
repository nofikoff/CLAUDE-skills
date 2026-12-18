# ADR-032: Quick's second finder gets an explicit target, keeps its findings apart from candidates, and render guards the trigger only for runs whose skill text knows the role

- **Affects:** skills/review2/SKILL.md · skills/review2/scripts/review_run.py · skills/review2/references/report.md
- **Related:** [ADR-031](adr-031-quick-review-runs-code-review-as-second-finder.md) · [ADR-004](adr-004-review-hypotheses-neutral-checker-both-modes.md)

> Correction 2026-11-06: в прогонах, где `init` посчитал `escalation_auto`, защиты `render` считают эскалацию от строки session или от причин `init` и сверяют причину `skipped` с фактами прогона — [ADR-034](adr-034-review2-escalation-trigger-computed-by-init.md). Причина `scope не передаётся в /code-review` из контракта убрана.

## Context

ADR-031 включил встроенный `/code-review high` вторым finder'ом quick. Осталась механика: как передать ему scope прогона, где в данных прогона лежат его находки, чтобы ни одна не потерялась и не посчиталась дважды, и как `render` держит триггер, если сессии читают `~/.claude` вживую (конституция §I). Решено в пакете specs/014 (растворён 2026-11-05).

## Decision

Цель передаётся явно — `<BASE>...HEAD`, `<ref>..HEAD` или буквальная команда diff; находки лежат в envelope `code-review-1.json` под `items`, у каждой ровно одна судьба (`dedupe.merged` или гипотеза `code-review:CR<n>`); `render` отказывает при `dispatched` без эскалации или с явным `prev` (`run.json.prev.explicit`) и только в прогонах, начатых с `init --code-review-contract`.

## Consequences

- Positive: находка второго finder'а без судьбы или с двумя валит `render` с её id, а не пропадает молча.
- Positive: прогон без флага — данные прошлых прогонов, `/review2-full`, сессия со старым текстом скилла — собирается в тот же отчёт, что до роли.
- Negative / trade-offs: для `uncommitted` и `staged` цель — свободный текст, который recipe встроенного скилла толкует сам. `staged` проверен один раз 2026-11-05 (work-admin: первая git-команда агента — `git diff --cached`, unstaged файл не разобран); `uncommitted` вживую не проверен.
- **Rejected: цель словом `branch`, как при ручном вызове.** Встроенный скилл сам выбирает базу (`@{upstream}`, иначе `main`) и при грязном дереве добавляет его в scope; у веток с `--no-track` и базой `staging` это другой diff, чем у reader'а.
- **Rejected: находки как `candidates` с судьбой.** Уникальная находка шла бы к skeptic'у с презумпцией опровержения, что ADR-004 отвергает для утверждений «нарушение возможно»; и severity у находок нет.
- **Rejected: гипотезы из находок в `decisions.json`.** Это файл решений session, а `render` читает гипотезы только из envelope; связь `CR<n>` → `H<n>` осталась бы в двух файлах.
- **Rejected: gate по любому `run.json.prev`.** Прошлый отчёт того же slug находит и первый раунд `/orchestrate-plan`; второй finder пропадал бы там, где ADR-031 его включает.
- **Rejected: `run.json` версии 3 из нового `init` вместо флага.** Её получил бы и прогон старого текста скилла, вызвавший `init` после сохранения скрипта; версия не различает, знает ли текст о роли.
