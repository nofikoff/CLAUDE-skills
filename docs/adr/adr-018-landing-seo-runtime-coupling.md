# ADR-018: /landing and /seo call each other's status script found beside their own, on the same interpreter, within one 5-second budget

> **Superseded by:** ADR-021 (partial)

- **Affects:** skills/landing/scripts/landing_status.py · skills/seo/scripts/seo_status.py · skills/seo/references/modes/domain.md · skills/seo/references/modes/core.md · skills/seo/references/modes/map.md · skills/landing/references/contract.md
- **Related:** [ADR-017](adr-017-landing-skill-separate-from-seo.md) · [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md)

## Context

ADR-017 оставил скиллам одну связь — вызов статус-скрипта соседа и поле `owner` находки. Остались вопросы исполнения: где лежит сосед, каким интерпретатором его запускать, сколько ждать, как режимы `/seo` читают цепочку, когда последней строкой статуса стала строка соседа, и какая команда `/seo` владеет блоками `seo-*` посадочной страницы. Решено в пакете specs/009 (растворён 2026-10-12).

## Decision

Сосед — `<skills>/<сосед>/scripts/<сосед>_status.py` рядом с собственным скриптом, вызов — `sys.executable` с теми же `--root` и `--today`, общий бюджет 5 с на все вызовы одного статуса; режимы `/seo` читают цепочку через `seo_status.py --next`; блоки `seo-*`, кроме `seo-internal-links` (`/seo map`), принадлежат `/seo page <page>`.

## Consequences

- Positive: тесты связи строят fixture-установку обоих скиллов во временном дереве `skills/` и подставляют соседа файлом по тому же пути — рабочий код не знает о тестах.
- Positive: прогон на `/usr/bin/python3` проверяет на 3.9 и соседа: он запускается тем же интерпретатором.
- Positive: режимы `domain`, `core`, `map` не зависят от формы полного статуса.
- Negative: каждый полный `seo_status.py` порождает два процесса `/landing`; набор тестов `/seo` вырос примерно с 35 до 78 с (2026-10-12).
- Negative: зависший сосед держит статус до 5 с.
- **Rejected: флаг `--neighbour PATH` или переменная окружения для подмены соседа в тестах.** Крючок только для тестов в рабочем коде; fixture-дерево проверяет то же самое без него.
- **Rejected: `python3` из `PATH` для соседа.** На машине автора это 3.14, и сосед на 3.9 (ADR-012) не проверялся бы.
- **Rejected: вызов соседа без таймаута.** Зависший сосед повесил бы собственный статус.
- **Rejected: режимы `/seo` читают последнюю строку полного статуса.** Её занимает строка соседа; позиция строки — не контракт.
- **Rejected: блоки `seo-*` посадочной страницы — команде `/seo article <page>`.** `article` строит требования и черновик страницы базы знаний по кластеру; `<title>` и H1 опубликованной страницы услуги — другая работа.
