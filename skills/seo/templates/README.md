# Proposal templates

A pair of pages for a client SEO proposal: `proposal-plan.html` (what is wrong and what to do) and `proposal-estimate.html` (work list, days, timeline). Outside the modes: no `docs/seo/` file is read or written. Reference instance: a 10-page WordPress/Elementor client site, 2026-10-23 — the default day counts in the estimate are calibrated on that site and are re-estimated per project.

## Filling

- Copy both, replace every `{{…}}`, delete the `<!-- … -->` guidance comments. Medium, file name and header follow `~/.claude/rules/local-html-deliverables.md`; the client's own folder wins over `docs/_local/reports/` when the author names one.
- Reader is the owner and the executor at once: every term is glossed at first mention, every task carries Что / Зачем / Готово, когда.
- No reference to a draft, an earlier audit or anyone else's review the client handed over — the plan stands on its own measurements.

## Plan

- Order: Главное → Вопросы владельцу → Что проверено → План работ (stages 0–5) → title table → Appendix A (measurements, how to repeat) → Appendix B (Google sources, each tied to a task).
- **Every question to the owner lives in `#asks`**, numbered across Решения / Уточнить факты, `id="qN"`. A task waiting on one gets `<a class="chip ask" href="#qN">` in `.top` and the sentence inside `mark.q`. A question found only inside a task is a defect.
- **Long enumerations collapse under «Подробнее»** (`details.more`): a task shows number, title, priority and owner; a findings cell shows its first sentence. Short items stay open. Each section with accordions gets its own `.toggle-all`.
- Effort figures never appear in the plan; they live in the estimate.

## Estimate

- Days, never hours. Two scales held apart: трудоёмкость (person-days, 8 h, the basis of cost) and срок (working days of the calendar, parallel executors).
- Every row states the scope its days are for («421 изображение», «20 моделей»); anything beyond goes to «Работы сверх объёма» as a per-unit norm.
- Stage totals = subtotals of the work list; «Дни графика» = the `rows` array in the script; owner deadlines in «От чего зависит срок» = the yellow Gantt rows. Cost appears only when the author gives day rates.

## Measurement, in both files

Author's framing, kept verbatim in substance: baseline before any change (0.1 Search Console snapshot, 0.4 positions on 20–30 local queries); Google notices a change in 2–3 weeks; efficiency is judged about one month after handover; control measurements at 1, 2 and 3 months; external optimization continues 2–3 months after handover.

## Before sending

```bash
F=<file>.html; comm -23 <(grep -o 'href="#[^"]*"' "$F" | sed 's/href="#//;s/"//' | sort -u) <(grep -o 'id="[^"]*"' "$F" | sed 's/id="//;s/"//' | sort -u)   # broken anchors: must print nothing
grep -n '{{' "$F"                                                                                                                                      # unfilled placeholders: must print nothing
```

Then render at 390 px in both themes: `scrollWidth` equals the viewport, accordions and the Gantt tooltip work.
