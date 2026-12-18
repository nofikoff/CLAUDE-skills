# ADR-023: A /seo audit goes stale by age, not by commit

- **Affects:** skills/seo/scripts/seo_status.py · skills/seo/references/contract.md
- **Related:** [specs/011-seo-audit-links](../../specs/011-seo-audit-links/spec.md) · [ADR-019](adr-019-landing-audit-staleness-by-commit-sha.md)

## Context

`/seo status` должен показывать, когда аудит пора перезапустить. У соседнего `/landing` аудит устаревает по commit (ADR-019): он оценивает одну страницу, чьи файлы лежат в репозитории проекта. Аудит `/seo` измеряет живой сайт и Search Console.

## Decision

Аудит `/seo` устаревает, когда его возраст больше `AUDIT_MAX_AGE_DAYS` (30 дней) в `scripts/seo_status.py`.

## Consequences

- Positive: правка в CMS, новая страница, сдвиг позиций — всё, что идёт мимо git проекта, — тоже ведёт к перезапуску.
- Negative: аудит, который стал неверен в день commit шаблона, статус покажет свежим до порога; повторный запуск после правки — шаг автора.
- **Rejected: устаревание по sha, как у `/landing` (ADR-019).** Сайт меняется и без commit проекта — CMS, контент, данные Search Console, — и по sha такой аудит выглядел бы свежим бессрочно.
