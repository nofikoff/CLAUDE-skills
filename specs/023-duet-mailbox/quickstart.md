# Quickstart: validating the Duet mailbox

Контракты — [duet-tools.md](contracts/duet-tools.md), [hook-socket.md](contracts/hook-socket.md), [settings-hooks.md](contracts/settings-hooks.md); схема — [data-model.md](data-model.md).

## Prerequisites

- `uv`, `gitleaks` 8.30+, `cloudflared` в PATH launchd (абсолютные пути пишет `duetctl.py install`).
- Аккаунт Cloudflare с зоной хоста почтового ящика; аккаунт Duet, в котором можно добавить custom connector.
- Реальный хост внесён в список алиасов приватного репозитория до первого коммита, где он мог бы появиться (FR-018).

## 1. Unit and integration tests

```sh
cd ~/.claude/mcp/duet-mailbox
uv run --with 'mcp>=2,<3' python -m unittest discover -s tests          # почтовый ящик
/usr/bin/python3 -I -m unittest discover -s tests -p 'test_hook.py'      # hook на системном 3.9
```

Expected: все тесты проходят; `test_hook` — под Python 3.9.6. Форма `-m unittest tests/test_hook.py` под `-I` не работает: `-I` убирает cwd из `sys.path`, и модуль `tests.test_hook` не импортируется (проверено 2026-12-18).

## 2. Local install, no tunnel

```sh
python3 duetctl.py install --no-tunnel      # каталог состояния, токен, launchd-agent почтового ящика
python3 duetctl.py status
```

Затем правка `~/.claude/settings.json` по `contracts/settings-hooks.md` (основная сессия, одна запись).

Expected: `status` — почтовый ящик отвечает, `hook.sock` с правами `0600`, каталог `0700`, `git -C ~/.claude status --porcelain` не показывает ничего из каталога состояния.

## 3. Observation across accounts (US1, SC-001, SC-002)

1. Открыть интерактивную сессию под аккаунтом cswap A, задать запрос; переключить аккаунт на B, открыть вторую сессию, задать запрос.
2. Вызвать `list_sessions` и `read_messages` локальным MCP-клиентом с токеном на `http://127.0.0.1:8932/duet`.

Expected: обе сессии в списке за ≤ 5 с после запроса; по каждой — запрос и ответ; ни одного вопроса и флага при запуске.

4. `claude -p "ок"` из той же оболочки и `/orchestrate-plan`-субагент в сессии → в журнале ничего нового (FR-019).
5. `/clear` в живой сессии → имя то же, состояние `idle` (SC-009).

## 4. Delivery (US2, SC-004)

1. `send` простаивающей сессии → за ≤ 15 с она отвечает; `read_messages` показывает `result` с `reply_to`.
2. `send` сессии в работе → сообщение приходит в конце её хода.
3. Три `send` сессии в работе → одна порция в конце хода, один ответ. Простаивающей сессии Duet шлёт вызовы последовательно (~1,2 с между ними), а ожидатель забирает каждый сразу, поэтому там порций три, каждая с ответом; порция собирает только то, что уже лежит в очереди (FR-024).
4. `send` завершённой сессии → `session_not_running`.

## 5. Public entrance (SC-006)

1. Named tunnel, DNS-запись и правило WAF в Cloudflare — основная сессия через Playwright в аккаунте автора; после `cloudflared tunnel route dns` удалить `~/.cloudflared/cert.pem`: для `tunnel run` нужен только файл credentials tunnel, а `cert.pem` управляет всеми tunnels аккаунта. Затем `python3 duetctl.py install --host <хост> --credentials ~/.cloudflared/<TunnelID>.json` (tunnel-agent; файл credentials — тот, путь к которому печатает `cloudflared tunnel create`: `cloudflared.yml` называет tunnel по TunnelID, потому что имя требует `cert.pem`, а его только что удалили).
2. С Mac: `curl -s -o /dev/null -w '%{http_code}' https://duet-mailbox.example.com/duet` → `403` (WAF: IP Mac не в диапазонах Anthropic).
3. Локально: запрос без токена → `401`; с `Host: evil.example` → `421`; через туннель на `/other` → `404`.
4. `python3 duetctl.py status` → строка «WAF: на месте (403)»; временно отключить правило в Cloudflare → «WAF: НЕТ (ответил почтовый ящик)» (FR-028).
5. Автор в своём терминале: `python3 duetctl.py rotate-token` кладёт новый токен в буфер обмена (`pbcopy`) и не печатает его (FR-016; `--print` — только для терминала автора); добавить custom connector в Duet (API key, `Authorization: Bearer`), спросить «чем я занят» — Duet перечисляет сессии из шага 3. Это же подтверждает, что Duet ходит из облака Anthropic (`research.md` R8).

## 6. Degradation (US3, SC-005)

1. `launchctl bootout gui/$(id -u)/local.claude.duet-mailbox`; поработать в сессии: ход не медленнее, ошибок нет, в `spool/` появились строки.
2. `launchctl bootstrap …`; за ≤ 1 мин события простоя в `read_messages`, spool пуст.
3. `python3 duetctl.py tunnel-off` → Duet получает ошибку недоступности; журнал продолжает расти.

## 7. Secrets (FR-010)

Вставить в запрос случайный `ghp_…` из 36 символов и значение из локального файла секретов → в `get_message` на их месте `[секрет вырезан: <rule>]`. Сломать вызов `gitleaks` (переименовать бинарник в PATH почтового ящика) → текст события `[не записано: ошибка фильтра секретов]`.
