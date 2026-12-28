# Skills prompt audit — leftovers

Находки аудита правил и skills под Opus 5.6 (2026-12-28), которые требуют кода, замера или нового источника. Номера в `Source` — из файлов `findings-*.json` в `docs/_local/rules-audit/opus-5-6/`.

## Open

### A. The full-page landing shot is scaled down before the model sees it
- **Next actor:** us
- **Closes when:** event: первый экран снимается отдельным файлом — `! grep -q 'первый экран — верхние 844' skills/landing/references/contract.md`
- **Affects:** skills/landing/references/contract.md · skills/landing/references/modes/audit.md
- **Filed:** 2026-12-28
- **Source:** E-20

#### Context
Контракт берёт первый экран с верхних 844 пикселей снимка всей страницы. Read уменьшает высокий снимок: 2026-12-28 страница 1200 × 6229 дошла до модели как 496 × 2576. У лендинга шириной 390 и длиной 8000 потеря ещё больше, а по первому экрану судят first-screen.1, first-screen.2 и mobile-layout.6. Нужен второй снимок размером с окно и имя файла для него в §Layout.

### B. Plan parsing and bundle packing are run by the model by hand
- **Next actor:** us
- **Closes when:** event: у `run_state.py` есть команда упаковки — `grep -qE "add_parser\(['\"]pack['\"]" skills/orchestrate-plan/scripts/run_state.py`
- **Affects:** skills/orchestrate-plan/SKILL.md · skills/orchestrate-plan/references/plan-format.md · skills/orchestrate-plan/scripts/run_state.py
- **Filed:** 2026-12-28
- **Source:** A-17

#### Context
Разбор шагов (B4), переименование (B4.5), классы веса и жадная упаковка полностью определяются текстом плана, но выполняет их модель, и отдельная проверка нужна потому, что результат может разойтись с алгоритмом. `run_state.py` уже читает те же заголовки. За моделью остаются два исключения из упаковки.

### C. The final-mode self-check runs after the skeptics it could have saved
- **Next actor:** us
- **Closes when:** decision: автор — переносить ли самопроверку final перед скептиками
- **Affects:** skills/review2-full/SKILL.md
- **Filed:** 2026-12-28
- **Source:** B-20

#### Context
Самопроверка режима final отбрасывает находки, на которые уже потрачен скептик на Opus. Перенос на шаг раньше сохраняет шлюз и экономит эти запуски. Замеров нет: среди сохранённых отчётов нет ни одного в режиме final.

### D. A reviewer has no place to report a serious pre-existing defect
- **Next actor:** us
- **Closes when:** event: у читателя и finder есть поле для старой ошибки — `grep -q '"pre_existing"' skills/review2-full/SKILL.md`
- **Affects:** skills/review2/references/common.md · skills/review2/references/report.md · skills/review2-full/SKILL.md
- **Filed:** 2026-12-28
- **Source:** B-24

#### Context
Правило «старая ошибка вне diff — не находка этого review» остаётся. Но поля для неё в ответе агента нет, поэтому серьёзное наблюдение теряется. Вариант: отдельный список с `file:line` в «Покрытии», вне таблицы и цикла исправлений.

### E. The basis of `STRIKING_MAX_DONORS` is not recorded
- **Next actor:** us
- **Closes when:** event: порог есть в таблице оснований — `grep -q 'STRIKING_MAX_DONORS' skills/seo/references/checklist.md`
- **Affects:** skills/seo/references/checklist.md · skills/seo/scripts/audit_measures.py
- **Filed:** 2026-12-28
- **Source:** D-24

#### Context
Константа решает, сколько страниц-доноров предлагает находка internal-links.6. `checklist.md` обещает основание каждого порога аудита, а у этого его нет. Если источника не найдётся, в таблице пишется, что это выбор skill.

### F. «Профиль Google Payments» points at the notification requirement
- **Next actor:** us
- **Closes when:** event: шаг не ссылается на GP-RTDN — `! grep -q 'профиль Google Payments для подписок — .GP-RTDN.' skills/mobile-app/references/store.md`
- **Affects:** skills/mobile-app/references/store.md
- **Filed:** 2026-12-28
- **Source:** E-15

#### Context
Строка GP-RTDN описывает уведомления через Cloud Pub/Sub, и режим `store` печатает её текст под заголовком о платёжном профиле. Нужна своя строка с источником Google о профиле платежей либо шаг без id.

## Closed
