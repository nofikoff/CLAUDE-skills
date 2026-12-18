## Density: a line carries information or it goes

Scope: everything a human will read — chat, `.md`, HTML pages, messages, tickets, UI copy, letters. Code comments are governed by `~/.claude/CLAUDE.md` §Code Comments; the principle there is the same, the wording is its own.

The rule files in `~/.claude/` are inside that scope, and they are the one place where the cost is not paid per reading: they load into context at the start of every session, so a padded line there is billed on every turn of every task, in every repository.

### Two tests, neither of them lexical

**1. The negation test.** Invert the claim. If nobody would ever assert the negation, the line goes.

- «Первая интеграция дороже остальных» → «первая не дороже» → nobody would stand up and claim that → out.
- «Нет права — значит запрет» → «система пропускает то, чего не поняла» → somebody will propose exactly that, and most systems are in fact built that way → stays.

The test does not cut general claims, it cuts **uncontested** ones. A general rule that closes off an alternative is content; a general rule nobody ever disputed is filler.

**The wording of the test is load-bearing, and the near-miss is «would the negation surprise me».** On the second example the two forms give opposite verdicts: the negation is thoroughly unsurprising — most systems do pass what they failed to parse — and the line still stays, because it is the thing being argued against. Surprise measures novelty; this test measures whether anyone is on the other side.

**2. Content fills the form, never the other way round.** Seven points is three cards of 3/2/2, not a nine rounded up to fill the grid. Padding to symmetry is forbidden outright, and the remedy is always the container — never a hunt for the ninth claim.

The second test matters more than the first because it hits the **generator** rather than the output. A layout chosen before the content exists issues a bill: nine cells, nine claims. Six are real and three are invented on the spot. The same mechanism produces "key takeaways", a third bullet in a list of two, and the paragraph that closes a section only because the section ended.

### When each test is applied

**Test 1 — a deletion pass before delivery.** Drop every line and see what breaks. Nothing broke — it was not needed. The pass runs on claims and never on navigation, so the exceptions in the next section are checked first: the opening summary breaks nothing when dropped, by design, and a pass that does not know that deletes it every time.

Without that pass the rule does not fire: filler is visible on re-reading, not while writing. While writing it feels like cohesion.

**Test 2 fires earlier — at the moment the container count is chosen**, before there is content to put in the cells. A deletion pass cannot recover it, because by then every padded line is individually defensible; that is exactly what §The case below records. What survives at delivery is one count: equal item counts across every card, column or section is the signal to recount the content, not confirmation that it came out even. `response-style.md` §Before sending item 5 is that slot.

### What the rule does NOT license

- **Cutting connectives.** «Поэтому», «то есть», «но», «из-за этого» are causal tissue, not water. `response-style.md` §Register protects them separately, and this page does not override it.
- **Cutting the opening summary** — and only that one. In chat it is the summary paragraph of `response-style.md` §Length and shape; in a report it is §1 and §2 of `report-structure.md`, the verdict and the question map, and nothing wider. Both repeat the body deliberately, because that is navigation. A free-form "Summary" section in a document is not covered here and stays banned by `~/.claude/CLAUDE.md` §Documentation Style.
- **Cutting a qualifier that changes a fact's standing.** «Не читал, беру из твоего сообщения» looks like a spare line and is not one.
- **Shortening for the sake of brevity.** Length follows the amount of information. What gets cut is the empty, not the long.

### The case this rule was written on

2026-09-16, the access-control briefing. Card "Следующая система", three bullets, the second one: «Дороже остальных только первая: на ней мы фиксируем, что именно отдаём наружу». The author read it and asked why it looked like a grim banality — asked correctly, there is zero content in it.

The diagnosis matters more than the line: a three-by-three card layout was chosen before there was content for nine bullets. There was content for six. The line is not "badly written" — it was written because a cell demanded filling.

### Rejected: a hook

A lexical scan catches the loudest filler («важно отметить», «стоит понимать», «это не просто X, это Y») and misses exactly the class this rule exists for: «первая дороже остальных» carries no marker word at all.

The better mechanical signal — a list item with no carrier in it (no digit, name, date or proper noun) — also fires on «нет права — значит запрет», i.e. on legitimate text, and a scan that fires on legitimate words trains me to ignore it. The terminology hook (`hooks/terminology_scan.py`) is a different class and does not reopen this: it matches exact banned forms, not filler.
