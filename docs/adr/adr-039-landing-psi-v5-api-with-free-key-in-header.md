# ADR-039: /landing reads PageSpeed Insights through its v5 API with a free key in a header

- **Affects:** skills/landing/scripts/psi_fetch.py · skills/landing/references/contract.md
- **Related:** [ADR-020](adr-020-landing-ga4-two-access-paths.md)

## Context

Режиму `audit` нужны числа Core Web Vitals страницы, полевые и лабораторные, а источники `/landing` только бесплатные. 2026-10-12 запрос без ключа к `pagespeedonline/v5/runPagespeed` вернул `429 Quota exceeded for quota metric 'Queries' and limit 'Queries per day'`: общая квота исчерпана (agreed in 010, retired `da087f4`).

## Decision

`psi_fetch.py` вызывает PageSpeed Insights v5 API через stdlib `urllib` с бесплатным ключом Google Cloud из `~/.claude/.psi-key`, передаёт ключ заголовком `X-goog-api-key` и сохраняет ответ целиком в `docs/_local/landing/psi/`.

## Consequences

- Positive: один ответ даёт и полевые метрики (`loadingExperience`), и лабораторные (`lighthouseResult.audits`); сохранённый файл — сырьё, к которому аудит возвращается, как к выгрузке `ga4`.
- Negative / trade-offs: без файла ключа пункты блока `speed`, которым нужен PSI, пропускаются с причиной (`contract.md` §Sources); ключ кладёт автор, скрипт выходит с кодом 4.
- **Rejected: WebFetch по адресу API.** Инструмент пересказывает ответ малой моделью, а метрики нужны числами.
- **Rejected: CrUX API.** Ему тоже нужен ключ, и он не даёт лабораторных метрик.
- **Rejected: Lighthouse через Playwright.** Только лабораторные данные с машины автора, полевых нет.
- **Rejected: ключ параметром `key=` в адресе запроса.** Адрес с ключом попадает в текст исключений `urllib` и в любой журнал; заголовок в адрес не входит, а вырезание ключа из ответа остаётся второй линией защиты.
