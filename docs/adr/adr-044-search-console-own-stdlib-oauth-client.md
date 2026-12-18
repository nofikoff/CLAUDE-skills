# ADR-044: Search Console is read through our own stdlib OAuth desktop client under the personal Gmail

- **Affects:** skills/seo/scripts/gsc_fetch.py
- **Related:** [docs/specs/gsc-oauth-app.md](../specs/gsc-oauth-app.md) · [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md)

> Correction 2026-12-16: документ OAuth-клиента ведётся в приватной части (ADR-065); в публичном клоне ссылки Related и Decision на него никуда не ведут.

## Context

Источник `gsc` режима `/seo core` читает Search Analytics ресурсов, где пользователь — личный аккаунт автора. Скрипты скилла работают на stdlib (ADR-012), а grant `gsheets` ограничен scope `drive.file` (agreed in 008, retired `b20f226`).

## Decision

`gsc_fetch.py` проходит OAuth desktop-клиента с redirect на `http://127.0.0.1:<port>` и PKCE на stdlib, со scope `webmasters.readonly`, под личным проектом Google Cloud; клиент описан в приватной части.

## Consequences

- Negative / trade-offs: приложение External в статусе Testing выдаёт refresh token на 7 дней; повторный `auth` раз в неделю — принятая цена. Нужна ли проверка Google при переводе в Production — не проверено.
- **Rejected: grant `gsheets`.** Он даёт только `drive.file`, и расширять его README `gsheets` запрещает.
- **Rejected: service account.** Подпись JWT RS256 недоступна в stdlib.
- **Rejected: OAuth-приложение Internal под рабочим Google Workspace.** Автор читает Search Console под личным Gmail.
