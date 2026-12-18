# Mode: status

Что из работы над приложением в проекте есть: исследования, черновики экранов, аудиты, покрытие checklist аудитами, нарушения контракта, факты скилла с истёкшим `recheck_after` и следующая команда.

- **Inputs:** `docs/_local/research_notes/YYYY-MM-DD-mobile-app/<topic>.md` · `docs/_local/reports/YYYY-MM-DD-mobile-app-<flow>.html` · `docs/mobile-app/audits/<target>.md` · [checklist.md](../checklist.md) · [store.md](../store.md), [stack.md](../stack.md), [patterns.md](../patterns.md), [domains/](../domains/)
- **Outputs:** ответ автору, без файлов
- **Contract:** [Layout](../contract.md#layout) · [Audit file](../contract.md#audit-file) · [Freshness](../contract.md#freshness)

## Procedure

1. Из текущего каталога:

   ```bash
   python3 ~/.claude/skills/mobile-app/scripts/mobile_app_status.py
   ```

2. Stdout печатается как есть, вне блока кода, без добавлений. Ненулевой код или пустой вывод — stderr автору и стоп; статус другим способом не собирается.

Флаги скрипта: `--root DIR` — корень проекта, `--today YYYY-MM-DD` — дата, от которой считаются возраст и `recheck_after`, `--next` — только следующая команда одной строкой. Скрипт ничего не пишет.
