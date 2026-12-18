# Usage thresholds — context fill and the cswap quota pool

- **Maintainer:** —
- **Related ADRs:** [ADR-036](../adr/adr-036-usage-numbers-from-status-line-snapshot-and-cswap-pool.md) · [ADR-037](../adr/adr-037-quota-exhaustion-holds-until-reset.md) · [ADR-038](../adr/adr-038-close-step-without-handoff-or-commit.md)
- **Code:** `statusline-command.sh` · `hooks/usage.py` · `hooks/usage_line.py` · `hooks/usage-thresholds.json` · `skills/orchestrate-plan/SKILL.md` §L2, §R3 · `hooks/harness_selftest.py`

## Purpose

Что значат числа заполнения контекста и квот, откуда они берутся и что обязано держаться в каждом месте, которое их пишет или читает.

## Contract

### CLI `hooks/usage.py`

```
python3 ~/.claude/hooks/usage.py quota   [--json] [--model NAME]   # решение по пулу
python3 ~/.claude/hooks/usage.py context --session ID [--json]     # заполнение одной сессии
python3 ~/.claude/hooks/usage.py line    --session ID              # вывод UserPromptSubmit + отметки
```

Exit `0`, когда ответ собран (в том числе `unknown`); `2` — ошибка вызова, в том числе id сессии вне `[A-Za-z0-9][A-Za-z0-9._-]*` (проверка `fullmatch`).

`quota --json`:

```json
{"stop": false, "unknown": false, "nearest_reset": "2026-11-08T15:59:59Z",
 "accounts": [{"number": 2, "active": false, "disabled": false, "five_hour": 99.0, "seven_day": 34.0,
               "scoped": [{"name": "Fable", "pct": 0.0}], "age_seconds": 704,
               "switch_threshold": 98.0, "weekly_threshold": 98.0, "exhausted": true, "frees_at": "2026-11-08T15:59:59Z"}]}
```

`exhausted` — `true` / `false` / `null` (неизвестно, рядом `why`); `unknown: true` пула тоже несёт `why`.

`context --json`: `{"known": true, "tokens": 412000, "window": 1000000, "used_pct": 41.2, "pct_window": 1000000, "age_seconds": 12}` или `{"known": false, "why": "…"}`. Окно неизвестно → `used_pct: null`, `pct_window: null`, токены есть.

`window` — окно модели (`context_window_size`), `pct_window` — окно, долей которого служит `used_pct`. Когда процент считается от меньшего окна auto-compact, `pct_window` = `tokens × 100 / used_pct` (см. Neighbour systems). Пороги сравниваются с `used_pct`, то есть с окном auto-compact: именно там Claude Code сожмёт контекст.

### Решение по пулу

- Аккаунт исчерпан для модели M: `five_hour ≥ switch_threshold`, или `seven_day ≥ weekly_threshold`, или бакет `scoped`, чей `name` в нижнем регистре входит в M в нижнем регистре (`Fable` ↔ `claude-fable-5-1`), и его `pct ≥ weekly_threshold`. Без `--model` бакеты показываются, но не считаются.
- Окно на пороге или выше исчерпано до своего `resetsAt` при любом `age_seconds` (ADR-037); устаревшее окно без `resetsAt` не засчитывается.
- Аккаунт неизвестен: `usageStatus` не `ok`, нет квот, исчерпывающего окна нет, а `age_seconds > freshness_seconds` или нужное окно отсутствует или уже сброшено.
- Пул: есть известный аккаунт с запасом → `stop: false`; все известны и исчерпаны → `stop: true`; иначе `unknown: true`. Неизвестное не останавливает никогда.
- Отключённый аккаунт (`disabled: true`) в пул не входит. `schemaVersion` не `1` или `disabled` не bool (в том числе `1`/`0`) → пул `unknown`: членство в ротации не определить.
- `frees_at` аккаунта — самый поздний `resetsAt` его исчерпывающих окон; `nearest_reset` — самый ранний `frees_at` по пулу.

### Пороги — `hooks/usage-thresholds.json`

```json
{"context": {"warn": 60, "close_step": 75}, "quota": {"warn": 95}, "freshness_seconds": 600}
```

Нет файла или он не разбирается → действуют эти значения, а строка модели называет причину (`thresholds: defaults (…)`). Порог исчерпания аккаунта здесь не хранится: только в `cswap`.

### Snapshot — `~/.claude/usage/sessions/<session_id>.json`

```json
{"session_id": "…", "observed_at": "2026-11-08T11:30:00Z",
 "context": {"tokens": 412000, "window": 1000000, "used_pct": 41.2},
 "effort": "xhigh", "model": "claude-opus-5-5",
 "rate_limits": {"five_hour": {"pct": 37, "resets_at": 1762617600}, "seven_day": {"pct": 22, "resets_at": 1762790400}}}
```

`tokens` = `current_usage.input + cache_creation + cache_read` (как у `ccstatusline`). `rate_limits` — только ключи `five_hour` и `seven_day*`, `null` у сессии без квот подписки. Квоты snapshot решают две вещи: сессия на подписке или нет, и нужен ли на этом сообщении вызов `cswap`.

### Отметки — `~/.claude/usage/delivered/<session_id>.json`

```json
{"context.warn": true, "context.close_step": false, "quota.5h.warn": true, "quota.7d.warn": false, "effort_checked": true}
```

Значение ≥ порога при отметке `false` → строка и отметка `true`; значение < порога → `false`; неизвестное значение отметку не трогает. Отметки сохраняются после выдачи строки: потерянная строка хуже повторной.

### UserPromptSubmit `hooks/usage_line.py`

```json
{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
  "additionalContext": "usage: context 76% (760k/1000k) — close-step: finish the current edit, offer /commit, do not start the next step until the author answers · 5h 37% · 7d 22% · account 3 · effort xhigh"}}
```

При `pct_window` меньше окна модели контекст пишется так: `context 77% of the ~398k auto-compact window (307k tokens; model window 1000k)`. Дробь `(307k/1000k)` рядом с процентом от другого окна запрещена: 2026-12-05 строка `76% (304k/1000k)` выглядела ошибкой хука.

Одна строка на пересечение снизу вверх, при нескольких сразу — со старшим порогом. Effort расходится с настроенным → плюс `systemMessage`; настроенный — `modelSettings.<model>.effortLevel`, иначе `effortLevel` ([agent-traps](agent-traps.md)). `cswap` читается только когда строка всё равно уходит, квота snapshot на `quota.warn` или стоит отметка `quota.*.warn`.

Сбой или выход за 0,95 с → пустой stdout, exit 0 и строка `<время> <исключение> at <файл:строка>: <сообщение>` в `~/.claude/usage/hook-errors.log`; журнал переписывается с нуля после 64 KiB. Self-test запускает hook на сессии без snapshot и пишет FAILED при ненулевом выходе, любом выводе или новой строке журнала.

### Invariants — every writer and reader

- В snapshot, строке модели и выводе `quota` нет путей, рабочего каталога, текста разговора, email, `organizationName`, `organizationUuid`; аккаунт называется номером `cswap`. Держат: jq allow-list в `statusline-command.sh`, сборка аккаунта заново в `evaluate_account`.
- Вывод и код выхода `statusline-command.sh` совпадают с `ccstatusline` байт в байт, в том числе при его сбое и при сбое записи snapshot.
- Обёртка добавляет не больше 50 мс; hook укладывается в 1 с и никогда не блокирует сообщение автора.
- Snapshot и отметки старше 7 дней удаляет обёртка при следующей записи; другого обслуживания нет.

### Neighbour systems (checked 2026-11-08)

- **`ccstatusline` 2.2.34** читает из payload строки состояния: `context_window.{context_window_size, current_usage, used_percentage}`, `rate_limits.{five_hour, seven_day, seven_day_opus, seven_day_sonnet}.{used_percentage, resets_at}`, `effort.level`, `model.id`. Отсутствующее поле — «неизвестно».
- **claude-swap (`cswap`) 0.29.0**, исходники `~/.local/share/uv/tools/claude-swap/…/claude_swap/`:
  - `disabled: true` — аддитивное поле строки `list --json`, у аккаунта в ротации его нет (`json_output.py:341`);
  - переопределение `cswap threshold` — поле `threshold` той же строки, только у аккаунта с переопределением (`json_output.py:346`);
  - `autoswitch.threshold` и `autoswitch.weeklyThreshold` — `config list --json`, `settings[]`; `weeklyThreshold` по умолчанию `null` и действует на 7d и все бакеты `scoped`, без него на всё действует порог аккаунта (`lines.py:window_line`);
  - исчерпанный аккаунт опрашивается раз в 600 с ±10% (`poll_policy.py:107`, `:117`).

- **Claude Code 2.1.337** (checked 2026-12-05) считает `context_window.used_percentage` от окна auto-compact, а не от `context_window_size`, хотя документация status line утверждает обратное. Поля с самим окном auto-compact в payload нет. Измерено на снимках: при `autoCompactWindow: "auto"` (400K у 1M-моделей) 306 691 токен дают 77%, после `1000000` 123 312 токенов дают 12%. Повторить: `jq '.context_window'` над stdin `statusline-command.sh`. Процент приходит целым, поэтому `pct_window` выводится из интервала `tokens × 100 / (used_pct ± 0.5)`. Окно модели внутри интервала означает, что процент считается от окна модели.

### Measurements (2026-11-08, author's machine)

- `cswap list --json` и `config list --json` — ~0,23 с каждый; `usage.py` зовёт их параллельно.
- Добавка обёртки к выводу строки состояния — медиана 21,5 мс, максимум 45 мс (30 прогонов).
- Hook с живым `cswap` — до 290 мс на python 3.15, до 443 мс на `/usr/bin/python3` 3.9.
- Исчерпанный аккаунт наблюдался 1296 с назад при пороге свежести 600 с — основание ADR-037.

## Edge cases

- Сессия без `rate_limits` (ключ API) → квоты в строке не показываются, контекст работает.
- Snapshot старше `freshness_seconds` → строки нет, отметки не меняются.
- Медленный `cswap` при пересечении контекста → строка уходит с `quota unknown (cswap timed out …)`.
- Две записи snapshot одной сессии одновременно → читатель видит один из двух целых файлов (`mv` временного файла).
