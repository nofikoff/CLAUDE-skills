# A line separator inside a findings cell cuts the table and drops the rows below it

- **Next actor:** us
- **Closes when:** event: read_findings и read_header делят аудит только по `\n` — `! grep -q 'splitlines()' skills/landing/scripts/landing_status.py`
- **Affects:** skills/landing/scripts/landing_status.py
- **Filed:** 2026-10-12
- **Source:** `97c64f5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

`read_findings` и `read_header` в `skills/landing/scripts/landing_status.py` делят аудит через `str.splitlines()`, а он режет и по U+2028, U+0085, `\x0b`, `\x0c`, `\x1c`–`\x1e`. Такой символ в ячейке — обычное дело для текста, скопированного со страницы. Первая часть строки получает нарушение «не та длина строки», вторая без ведущего `|` закрывает таблицу. Строки ниже выпадают из счётчиков, цепочки и `--handoffs` без собственного нарушения, номера строк в нарушениях расходятся с редактором.

## Action

Делить текст только по `\n` и снимать завершающий `\r`. Тест: ячейка с U+2028 и строка с владельцем `/seo` ниже неё.

## Trigger

Режим `audit` (пакет 2) начинает писать в ячейки текст со страницы.
