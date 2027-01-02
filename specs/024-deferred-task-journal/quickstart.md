# Quickstart: Deferred Task Journal

1. Тесты: `/usr/bin/python3 -m unittest discover -s ~/.claude/skills/later/tests`.
2. Служба: `later.py install && later.py status` — отметка жизни не старше 15 минут.
3. Весь путь на живой службе: поставить `check` со сроком в прошлом, дождаться прохода (`launchctl kickstart gui/$(id -u)/local.claude.deferred` — не ждать), найти отчёт, убедиться, что второй проход ничего не запустил.
4. Сообщение: одна задача, чья норма заведомо нарушена, — в чат пришло одно сообщение.
5. Через 30 дней, SC-002:

   ```sql
   SELECT task, due_key, COUNT(*) FROM runs WHERE outcome <> 'transient' GROUP BY task, due_key HAVING COUNT(*) > 2;
   ```
