# ADR-057: A security fix with no runtime path closes on a recorded author decision

> **Supersedes:** ADR-005 (partial) — a security fix hypothesis with no runtime path closes on a recorded human decision instead of never

- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md
- **Related:** [specs/018-review2-security-fix-closed-by-author-decision](../../specs/018-review2-security-fix-closed-by-author-decision/spec.md) · [ADR-005](adr-005-no-runtime-hypothesis-takes-two-keys.md) · [ADR-009](adr-009-security-row-floor-guards-the-human-stop.md)

> Correction 2026-11-11: пакет 018 снят — agreed in 018, retired `186ac16`; ссылка Related ведёт в историю git.

## Context

ADR-005 не даёт закрыть security fix-гипотезу двумя ключами `runtime: false`, а runtime-тест для текста документа невозможен. Поэтому такая гипотеза всегда давала High `[security] [fix-unconfirmed]`, строка уходила в `fix_seeds` следующего `init`, и цикл замыкался. work-backend, пакет 043, 2026-11-10: четыре `/review2` подряд остановили `/orchestrate-plan` на `SECURITY_FINDING` по сверке CHK017 с FR-022. Автор записал решение в Notes чеклиста (`9de1dab71`), но строка вернулась: render строит строки гипотез по таблице переходов, а записанных решений не видит.

## Decision

Security fix-гипотеза без пути исполнения закрывается третьим ключом: reader указывает записанное решение человека (`decided`), checker подтверждает его (`decision_confirmed`), а render находит строку в HEAD — под `docs/adr/` или `specs/`, без незакоммиченных правок, записанную commit без маркера цикла исправлений.

## Consequences

- Positive: выход, который R2 `/orchestrate-plan` обещает автору («отклони находку записью в ADR или spec, commit, запусти»), работает и для строк из гипотез. Закрытая гипотеза не даёт ни строки, ни seed.
- Positive: ADR-009 не нарушается. Пол High существует, чтобы стоп R2 дошёл до человека и получил его решение. Когда решение записано и найдено в HEAD, стоп свою работу сделал.
- Negative: render не отличает человека от агента. Строку, которую записал цикл исправлений (`[plan: <id>]`, `fix(review)`), render отвергает по `git blame`. Строку, которую агент интерактивной сессии записал и закоммитил без маркера, render засчитывает. Риск принят: в интерактивной сессии автор присутствует и видит commit. Промпт review-fix `/orchestrate-plan` к тому же запрещает такие записи.
- Negative: каждое невыполненное условие оставляет строку High и называет себя в «Гипотезы»; INCONCLUSIVE, BROKEN, `[disputed]` и не-security гипотезы решение не трогает.
- **Rejected: двух агентов достаточно, если артефакт лежит вне исходников (`docs/`, `specs/`, `*.md`).** ADR-005 уже отверг вывод по расширению: признак пишет тот же reader, и ключ остаётся один.
- **Rejected: строка остаётся, но не уходит в `fix_seeds` при двух ключах `runtime: false`.** High остаётся в таблице, и R3 гонит на неё implementer.
- **Rejected: ссылку на решение пишет сессия в `decisions.json`.** Ключ один, и держит его сессия, которой нужна разблокировка; quick-сессия по контракту файлы не читает.
- **Rejected: решение читает R2 `/orchestrate-plan`.** Находки начинает судить оркестратор, а `/review2` вне оркестратора всё так же показывает High; ломается граница «review судит, оркестратор считает».
- **Rejected: сверять автора commit с git `user.name` или требовать подписанный commit.** Агент коммитит от имени автора, поле одинаковое; подписей в репозиториях автора нет, и решение 043 не прошло бы.
- Follow-ups: таблица переходов — `skills/review2/references/hypotheses.md` §Verdict transitions; тексты заметок — `skills/review2/scripts/review_run.py` `author_decision()`.
