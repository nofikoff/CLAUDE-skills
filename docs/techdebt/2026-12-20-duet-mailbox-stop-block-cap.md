# duet-mailbox: нет собственного предела подряд идущих `decision: block` на Stop

- **Next actor:** us
- **Closes when:** event: в hook есть предел подряд идущих block — `grep -q 'MAX_CONSECUTIVE_BLOCKS' mcp/duet-mailbox/hook.py`
- **Affects:** mcp/duet-mailbox/hook.py · mcp/duet-mailbox/duet_mailbox/intake.py
- **Filed:** 2026-12-20
- **Source:** сообщение автора 2026-12-20; образец — github.com/ebin198351-akl/agent-room (не читал, беру из сообщения автора)

## Context

Почтовый ящик не отдаёт порцию при `stop_hook_active: true` (`research.md` R4), и это единственная защита от цепочки продолжений. Предел Claude Code — 8 подряд, он сбрасывается вызовом инструмента и поднимается переменной окружения, так что на него опираться нельзя.

## Action

Считать подряд идущие `block` за цикл и отдавать порцию не дальше своего предела, помимо `stop_hook_active`. Имя константы — `MAX_CONSECUTIVE_BLOCKS`; значение выбрать по образцу.

## Definition of Done

- [ ] тест: цепочка из предела + 1 продолжений — последнее не получает порцию
- [ ] `contracts/hook-socket.md` §deliver называет предел
