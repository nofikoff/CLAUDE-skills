# ADR-058: A point's place history is kept per language of the results page

> **Supersedes:** ADR-035 (partial) — the history of a point no longer mixes the places its snapshots named in other languages

- **Affects:** skills/seo/scripts/seo_core.py · skills/seo/scripts/serp_file.py
- **Related:** [ADR-035](adr-035-serp-point-with-history-accepts-only-its-place.md) · [ADR-027](adr-027-serp-device-place-confirmed-by-own-snapshot.md) · [techdebt](../techdebt/2026-11-06-seo-serp-device-place-falls-back-to-ip.md)

## Context

Google пишет место в подвале на языке выдачи. 2026-11-22 на delta.example одна точка kyiv на `uk` подписана «Україна Хрещатий яр, Київ», а на `ru` — «Украина Хрещатий яр, Киев». ADR-035 сверял место со всеми снимками точки, поэтому первый `ru` снимок получил код 4 дважды, хотя подвал и cookie `UULE` показывали Киев. Прошёл он только с `--new-place`.

## Decision

`own_snapshot` и `point_snapshot` ищут историю места среди снимков той же точки и того же `lang`; проверка места другой географии (`foreign_snapshot`) остаётся без учёта языка.

## Consequences

- Positive: первый снимок нового языка у собранной точки идёт тем же путём, что первый снимок точки вообще (ADR-027): решает cookie, `--new-place` не нужен.
- Negative: на первом снимке языка cookie может отставать на загрузку (ADR-035, Context), и место IP автора с cookie у цели пройдёт. Это тот же риск, что ADR-027 уже принял для первого снимка точки; со второго снимка языка история снова останавливает чужое место.
- **Rejected: словарь соответствий `uk`↔`ru` для подписей мест.** Подпись — свободный текст Google с районом и городом. Словарь покрыл бы только уже увиденные места, а каждое новое снова остановило бы сбор.
- **Rejected: оставить `--new-place` на каждый новый язык точки.** Это загрузка и слово автора на каждую пару «точка × язык». Хуже того, автор привыкает подтверждать флаг не глядя, а именно на этом подтверждении держится ADR-035.
