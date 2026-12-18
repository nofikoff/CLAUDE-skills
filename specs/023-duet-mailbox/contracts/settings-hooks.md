# Contract: hook registration in `~/.claude/settings.json`

Одна правка основной сессии через Edit (constitution I и VI; `hooks/scope_check.sh` запрещает её субагентам). Существующие записи не трогаются; новые добавляются в те же списки событий. Путь — через `~`, как у остальных hooks: файл публичный и общий для профилей cswap.

`H` ниже = `python3 -I ~/.claude/mcp/duet-mailbox/hook.py`.

| Event | Command | Fields |
|---|---|---|
| `SessionStart` | `H observe` | `"async": true` |
| `SessionStart` | `H wait` | `"asyncRewake": true, "timeout": 86400` |
| `UserPromptSubmit` | `H observe` | `"async": true` |
| `Stop` | `H deliver` | `"timeout": 2` |
| `Stop` | `H wait` | `"asyncRewake": true, "timeout": 86400` |
| `StopFailure` | `H observe` | `"async": true` |
| `Notification` | `H observe` | `"async": true` |
| `SessionEnd` | `H observe` | `"async": true` |
| `Interrupt` | `H observe` | `"timeout": 1` (на `Interrupt` поля `async` и `asyncRewake` игнорируются) |

Invariants:

- Каждый запуск `H` завершается с кодом 0, кроме `wait` с доставленным сообщением (код 2); любое исключение ловится, пишется в `~/.claude/duet-mailbox/logs/hook.log` и даёт код 0 (FR-012; образец — `hooks/usage_line.py`).
- Нет каталога состояния или `config.json` (публичный клон без установленного почтового ящика) → `H` сразу выходит с кодом 0.
- `harness_selftest.py` проверяет, что зарегистрированный скрипт существует; путь выше этому удовлетворяет.
