# /landing audit has never run its PSI and browser-GA4 paths on a real page

- **Next actor:** us
- **Closes when:** decision: автор — приёмка `/landing audit` на странице, чьё свойство GA4 открыто только в браузере, с ключом PSI
- **Affects:** skills/landing/references/modes/audit.md · skills/landing/scripts/psi_fetch.py · skills/landing/references/checklist.md
- **Filed:** 2026-11-09
- **Source:** пакет 010, T028 (agreed in 010, retired `da087f4`)
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

## Context

Реальные аудиты есть только на nx-p (2026-11-04, `main` и `germany`). GA4 там шёл через `analytics-mcp`, а PSI пропущен: файла `~/.claude/.psi-key` нет (проверено 2026-11-09). Доступ к GA4 через интерфейс в браузере ([ADR-020](../adr/adr-020-landing-ga4-two-access-paths.md)) и `psi_fetch.py` против живого API ([ADR-039](../adr/adr-039-landing-psi-v5-api-with-free-key-in-header.md)) не выполнялись ни разу. Поэтому неизвестно, остаются ли на ручную работу одни ответы владельцу.

## Action

Положить ключ в `~/.claude/.psi-key` (chmod 600). В сессии из checkout сайта example.com с входом Google автора в Playwright запустить
`/landing audit home uk=https://www.example.com/ ru=https://www.example.com/ru/ en=https://www.example.com/en/`.
Главной нет в `docs/seo/map.md`, поэтому версии задаются явно. Ожидается 12 снимков (три языка, две ширины, окно и вся страница), выгрузка `ga4/<date>-home.csv` с `access` = `browser`, ответы PSI mobile/desktop и `docs/landing/audits/home.md`. Найденные расхождения процедуры исправить в `modes/audit.md` или `checklist.md` и прогнать оба набора тестов на `python3` и `/usr/bin/python3`. Аудит в репо example.com не коммитится без решения автора.

## Definition of Done

- [ ] `/landing status` в репо example.com: аудит `home` без нарушений контракта
- [ ] каждый `item` есть в `checklist.md`, ни один `evidence` не пуст
- [ ] `## Scope` называет доступ GA4 `browser` и ответы PSI; если checklist предложил «Почему мы» отдельной страницей, там же записано расхождение с ADR-021 репо example.com
- [ ] автор подтвердил, что руками были только ответы владельцу (SC-003 пакета 010)
