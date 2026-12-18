# ADR-059: The FE↔BE contract seam is a hypothesis source of the ordinary review, and sibling-side findings stay out of the table

- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md · skills/review2/references/report.md · skills/review2/references/verify.md
- **Related:** [specs/019-review2-contract-seam](../../specs/019-review2-contract-seam/spec.md) · [ADR-060](adr-060-review2-contract-sibling-pairing.md) · [ADR-004](adr-004-review-hypotheses-neutral-checker-both-modes.md) · [ADR-009](adr-009-security-row-floor-guards-the-human-stop.md)

## Context

FE и BE одного тикета живут в двух repo (work-frontend и work-backend, subglish), и `/review2` каждой стороны видит только свой diff. Убранное поле ответа, новое обязательное поле запроса или новое значение enum ломают соседа при исполнении, а тесты обеих сторон зелёные: у каждой mock со старой формой. «Сводная таблица» — вход fix loop этого repo (`/orchestrate-plan` R3), и правку в соседнем repo он закоммитить не может.

## Decision

Шов — пятый источник гипотез обычного `/review2` и `/review2-full deep` (`source: contract:<METHOD /path>`, потолок 4/8), checker и skeptic читают соседа на записанном sha, BROKEN несёт `fix_side`, и только `here` становится строкой таблицы (`[contract]`), а `sibling`/`unknown` — блоком секции «Для соседнего репо».

## Consequences

- Positive: шов проверяет тот же нейтральный checker и тот же skeptic (ADR-004), что и остальные гипотезы, поэтому новой роли, модели и формы вердикта нет. Repo без объявления получает отчёт байт в байт прежний.
- Positive: fix loop не гоняет implementer по правке, которую он не может сделать. `[security]` в секции соседа останавливает R2 для человека, как `[disputed]` (ADR-009).
- Negative: блоки соседа никто не закрывает автоматически: их переносит человек, `/review-fix` только выносит их в «Требует решения автора».
- Negative: сторону правки выбирает checker по spec и ADR своей стороны; без них — `unknown`, и решает автор.
- **Rejected: режим `/review2 double`, который ревьюит две ветки разом.** Удваивает чтение ради малой доли diff, которая касается API, и даёт отчёт, чью таблицу fix loop ни одного repo не может закрыть целиком.
- **Rejected: отдельный finder шва.** Находку finder проверяет skeptic, настроенный опровергать; гипотезу — нейтральный checker, который идёт по пути исполнения в соседа. Для межрепозиторного дефекта, где потребитель вне этого repo, нужен второй (ADR-004).
- **Rejected: детерминированный diff OpenAPI вместо гипотез.** Сгенерированные типы есть не у каждой пары (у subglish FE их нет), а там, где есть, расходятся с кодом производителя — правдой о контракте остаётся код.
- **Rejected: находки соседа строкой таблицы с меткой.** R2 считает каждую строку в `findings_total`, R3 гонит implementer до нуля Critical/High, и строка, правка которой в другом repo, крутит цикл до исчерпания попыток.
- Follow-ups: таблица переходов — `skills/review2/references/hypotheses.md` §Verdict transitions; секция — `skills/review2/references/report.md` §What stays out of «Сводная таблица».
