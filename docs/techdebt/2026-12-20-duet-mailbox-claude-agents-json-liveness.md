# duet-mailbox: живость и имя сессии берутся из `ps lstart` и недокументированного файла

- **Next actor:** us
- **Closes when:** event: почтовый ящик не читает `lstart` — `! grep -q 'lstart' mcp/duet-mailbox/duet_mailbox/protocol.py`
- **Affects:** mcp/duet-mailbox/duet_mailbox/protocol.py · mcp/duet-mailbox/duet_mailbox/sessions.py · mcp/duet-mailbox/hook.py
- **Filed:** 2026-12-20
- **Source:** сообщение автора 2026-12-20 (не проверено по документации Claude Code в этой сессии)

## Context

Идентичность сессии — `pid` плюс `proc_start` из `/bin/ps -o lstart=`, имя — `name` из `<каталог конфигурации>/sessions/<pid>.json`; файл не документирован. По словам автора, `claude agents --json` (официальная команда, 2026) перечисляет интерактивные сессии с `pid`, `status`, `name` и `startedAt` в epoch ms.

## Action

Проверить формат ответа `claude agents --json`; взять из него живость и имя вместо `ps lstart` и файла сессии. Один вызов на `CLAUDE_CONFIG_DIR`: профили cswap держат свои каталоги.

## Definition of Done

- [ ] формат `claude agents --json` проверен на установленной версии и записан в `research.md`
- [ ] `proc_start` и `title` берутся из него; `data-model.md` §sessions обновлён
