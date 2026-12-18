# A quick review can leave every ADR and spec hypothesis unchecked below the limit

- **Next actor:** us
- **Closes when:** event: render отказывает, когда гипотезы требований ниже лимита остались без checker — `grep -q 'def test_requirement_hypotheses_below_the_limit_are_checked' skills/review2/tests/test_review_run.py`
- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md · skills/review2/SKILL.md
- **Filed:** 2026-11-09
- **Source:** пакет 004, SC-001 (agreed in 004, retired `8e3b3a0`); `docs/_local/scratch/2026-11-04-review2-main-since-82dcb0a.md`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

## Context

`hypotheses.md` §Limits и Step 5 `/review2` задают для гипотез источников 3–4 только потолок: «at most 6 others». `render` отказывает за превышение и молчит, когда сессия не отправила ни одной. В quick 2026-11-04 checker получили 7 гипотез по исправлениям, а H8–H12 (`spec:FR-039a`, `spec:FR-039`, `adr:ADR-028/029/030`) остались UNCHECKED при незаполненном лимите. Строка покрытия: «ADR по путям: 11 совпало, 0 проверено».

## Action

Сначала `hypotheses.md` §Limits называет пол: при незаполненном лимите отправляются все гипотезы источников 3–4 в пределах их доли. Затем `render` отказывает так же, как при превышении («проверено N при лимите M»), и тест.

## Definition of Done

- [ ] тест: quick, 7 гипотез по исправлениям и 3 `adr:` без вердикта при лимите 6 → render отказывает
- [ ] `hypotheses.md` §Limits и `SKILL.md` Step 5 называют пол
