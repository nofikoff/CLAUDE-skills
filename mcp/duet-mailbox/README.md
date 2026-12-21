# duet-mailbox — journal of every Claude Code session for Duet

Почтовый ящик записывает запросы автора и ответы Claude во всех интерактивных сессиях на этом Mac и отдаёт журнал Duet инструментами MCP через публичный вход; Duet может отправить сессии сообщение. Требования, решения и отвергнутые варианты — [spec.md](../../specs/023-duet-mailbox/spec.md) и [research.md](../../specs/023-duet-mailbox/research.md), протоколы — [contracts/](../../specs/023-duet-mailbox/contracts/), схема журнала — [data-model.md](../../specs/023-duet-mailbox/data-model.md).

## Layout

| Что | Где |
| --- | --- |
| Почтовый ящик | `server.py`, `uv run --script` под launchd; модули — `duet_mailbox/` |
| Hook сессий | `hook.py observe\|deliver\|wait` под `/usr/bin/python3 -I` (Python 3.9, только stdlib, [ADR-012](../../docs/adr/adr-012-skill-scripts-run-on-system-python-3-9.md)) |
| Установка | `duetctl.py` (Python 3.9, stdlib) |
| LaunchAgents | `~/Library/LaunchAgents/local.claude.duet-mailbox.plist`, `local.claude.duet-tunnel.plist` (`cloudflared tunnel run`) |
| Состояние | `~/.claude/duet-mailbox/` (`0700`, вне белого списка `.gitignore`): `mailbox.db`, `config.json` (`0600`: токен, хост, порт, пути `uv`, `gitleaks`, `cloudflared`), `hook.sock`, `spool/`, `logs/`, `cloudflared.yml`; `DUET_MAILBOX_HOME` подменяет каталог |
| Endpoint | `https://duet-mailbox.example.com/duet` снаружи, `http://127.0.0.1:8932/duet` локально; оба требуют `Authorization: Bearer <токен>` |
| Hooks | девять записей в `~/.claude/settings.json` по [settings-hooks.md](../../specs/023-duet-mailbox/contracts/settings-hooks.md) |
| Логи | `logs/mailbox.log` (ротация по размеру), `logs/hook.log` (сбои hook), `logs/{mailbox,tunnel}.{stdout,stderr}.log` (вывод под launchd) |
| Тесты | [quickstart.md](../../specs/023-duet-mailbox/quickstart.md) §1 |

## Operations

```sh
cd ~/.claude/mcp/duet-mailbox
python3 duetctl.py install --no-tunnel           # только локально
python3 duetctl.py install --host duet-mailbox.example.com --credentials ~/.cloudflared/<TunnelID>.json
python3 duetctl.py status                        # права, сокет, инструмент status, правило WAF снаружи
python3 duetctl.py tunnel-off                    # закрыть публичный вход; журнал пишется дальше
python3 duetctl.py rotate-token                  # новый токен в буфер обмена, прежний перестаёт действовать сразу
python3 duetctl.py uninstall [--purge]
launchctl kickstart -k gui/$(id -u)/local.claude.duet-mailbox   # перезапуск после правки кода почтового ящика
```

- **Значение токена не печатает ни одна команда по умолчанию.** Вывод команды, запущенной сессией Claude Code, попадает в transcript и в context модели (FR-016), поэтому `rotate-token` кладёт токен в буфер обмена, а `--print` — только для терминала автора. Сессия Claude Code `rotate-token` не запускает.
- **`install` повторяется безопасно**: токен создаётся только при первой установке, launchd agents перезагружаются, `tunnel-off` отменяется следующим `install`. `--credentials` — файл, путь к которому печатает `cloudflared tunnel create`; `cloudflared.yml` называет tunnel по TunnelID, потому что имя требует `~/.cloudflared/cert.pem`, а его удаляют сразу после `tunnel route dns`.
- **Без `gitleaks` почтовый ящик стартует, но тексты событий не записывает** — вместо них пометка `[не записано: ошибка фильтра секретов]` (FR-010). Путь к `gitleaks` записывает `install`; после установки `gitleaks` — снова `install`.
- **Почтовый ящик остановлен — hooks пишут события в `spool/`**, до 1 МБ на сессию; при запуске и раз в минуту он их забирает. Ожидатели доставки переподключаются раз в 10 с, поэтому перезапуск и сон Mac их не обрывают.
- **Правка `hook.py` действует со следующего запуска hook** во всех живых сессиях. Ожидатель, запущенный до правки, живёт со старым кодом до суток: при повышении `PROTOCOL_VERSION` прежняя версия остаётся в `SUPPORTED_PROTOCOLS` (`duet_mailbox/__init__.py`).

## What the author does

- **Cloudflare, один раз**: named tunnel и DNS-запись для хоста, затем custom rule WAF на хост с действием Block для всего вне исходящих диапазонов Anthropic ([research.md](../../specs/023-duet-mailbox/research.md) R8). После `cloudflared tunnel route dns` удалить `~/.cloudflared/cert.pem`: он управляет всеми tunnels аккаунта, а `tunnel run` нужен только файл credentials. `duetctl.py status` проверяет правило с Mac: «WAF: на месте (403)».
- **Duet, при подключении и после каждого `rotate-token`**: custom connector с URL `https://duet-mailbox.example.com/duet` и API key из буфера обмена в заголовке `Authorization: Bearer`.
- **Duet, после правки инструментов или `instructions`**: Plugins → Your plugins → Duet mailbox → ⋯ → «Refresh tools list», переподключать не нужно. Обновление сбрасывает на «Needs approval» права инструмента с изменённым описанием (замер 2026-12-21). Поэтому на вкладке Permissions верни «Always allow» всем инструментам, кроме `send`. Иначе утренняя сводка не вызовет `digest`: подтвердить вызов в ней некому.

## Token leak

1. `python3 duetctl.py tunnel-off` — публичный вход закрыт, журнал пишется дальше.
2. `python3 duetctl.py rotate-token` — новый токен в буфере обмена; прежний не действует уже со следующего запроса, перезапуск не нужен.
3. Найти, что сделано по токену после утечки. `access_log` хранит каждый внешний вызов без текста: время, инструмент, адресат, длину текста, `client_ip` из `CF-Connecting-IP`. Отправленные сообщения — таблица `messages` со статусом доставки. Текст как отправлен хранится только у сообщений в очереди (`queued`); у доставленных и недоставленных он уже без секретов, как в журнале, а `redacted_at` — время замены (пусто — замена ещё не прошла, обычно секунды). В журнале сессии каждое доставленное стоит событием `from_duet`, а ответ сессии на него — событием `result` с `reply_to` = `messages.id`. Время в журнале — UTC в форме `2026-12-18T21:00:00.000+00:00`, поэтому строки сравниваются как время:

   ```sh
   db=~/.claude/duet-mailbox/mailbox.db; since='2026-12-18T21:00:00.000+00:00'   # время утечки, UTC
   sqlite3 "$db" "SELECT at, tool, target, text_len, client_ip, outcome FROM access_log WHERE at >= '$since' ORDER BY at"
   sqlite3 "$db" "SELECT m.id, m.created_at, s.name, m.status, m.text FROM messages m
                  JOIN sessions s ON s.id = m.session WHERE m.created_at >= '$since' ORDER BY m.id"
   sqlite3 "$db" "SELECT reply_to, at, text FROM events WHERE kind = 'result'
                  AND reply_to IN (SELECT id FROM messages WHERE created_at >= '$since') ORDER BY id"
   ```

4. Новый токен — в connector Duet; публичный вход возвращает `python3 duetctl.py install --host duet-mailbox.example.com --credentials ~/.cloudflared/<TunnelID>.json`.

## Accepted risks

Причины принятия — [spec.md](../../specs/023-duet-mailbox/spec.md) §Clarifications, Review 2026-12-20.

- Многострочный PEM-ключ, пересекающий границу 64 КБ, может оставить фрагмент в журнале.
- Определение headless на Claude Code 2.1.336 и 2.1.346 не замерено.
- Сырой текст события лежит в файле spool, пока почтовый ящик его не заберёт.
- Allow по стране автора в IP access rules зоны срабатывает раньше правила WAF, поэтому с адресов этой страны вход закрыт только токеном. `duetctl status` с Mac автора поэтому пишет «WAF: НЕТ (ответил почтовый ящик, 401)» (Decision 2026-12-20 в spec.md).

## Rollback

1. Основная сессия удаляет девять записей hooks из `~/.claude/settings.json`; субагентам правка этого файла запрещена (`hooks/scope_check.sh`).
2. `python3 duetctl.py uninstall` оставляет каталог состояния с журналом, `uninstall --purge` удаляет и его.

Порядок безопасен в обе стороны. Без каталога состояния или `config.json` hook выходит с кодом 0 сразу; при каталоге без почтового ящика hooks до своего удаления пишут в `spool/` — не больше 1 МБ на сессию. Ожидатели, уже запущенные в сессиях, выходят сами: по завершении процесса сессии или через 86 000 с.
