# Bundle size is derived from wall-clock, but tokens are what we pay for

- **Next actor:** us
- **Closes when:** event: обоснование «Bundle target» в plan-format.md выведено из dispatch records — `grep -E '^- \*\*Bundle target' skills/orchestrate-plan/references/plan-format.md | grep -q 'dispatch record'`
- **Affects:** skills/orchestrate-plan/references/plan-format.md
- **Filed:** 2026-09-19
- **Source:** `397e931`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

`/orchestrate-plan` B5 держит target bundle около 60 % окна subagent'а — 600K на окне 1M ([`plan-format.md`](../../skills/orchestrate-plan/references/plan-format.md) «Bundle target»). Обоснование там — повторное чтение: каждый dispatch заново читает план, контракты и общие исходники (~180K), и меньший bundle платит это ещё раз. По токенам вывод обратный: крупный bundle дороже двух половинок.

> Correction 2026-10-01: при заведении долга target был константой `TARGET_KB = 600` в `SKILL.md` B5, а обоснованием — время (десять–двадцать tool calls по ~17 с); с тех пор он стал долей окна в `plan-format.md`, аргумент долга не изменился.

## Measured

Baseline 2026-09-19 — 393 transcript, которые писали subagent в work-backend с 2026-07-30, суммы по уникальным `message.id`, стоимость по list price (формула — [`docs/subagent-routing.md`](../subagent-routing.md) §Cost):

- implementer за период — $2 013 за 95 dispatch'ей, из них **71 % — cache read**, то есть повторное чтение растущего контекста на каждом turn;
- bundle S6 пакета 028 (session `101c646a`, Opus): 198 API turns, peak context 609K, $50.71 — из них cache read $37.04 (73 %), cache write $7.53, output $6.14.

### Dispatch records of package 010 (2026-10-13)

Дословно из Progress Log пакета 010 (agreed in 010, retired `da087f4`): три bundle стандартного tier и четвёртой строкой bundle S2 tier strong — Trigger его не считает, он оставлен для сравнения.

```
S1 dispatch 1  kind=bundle agent=implementer tier=standard model=claude-sonnet-5-5 effort=xhigh turns=40 minutes=30.4 input=80 cache_write=180521 cache_read=5427937 output=44394
S3 dispatch 5  kind=bundle agent=implementer tier=standard model=claude-sonnet-5-5 effort=xhigh turns=38 minutes=18.1 input=76 cache_write=159661 cache_read=4732225 output=37518
S4 dispatch 8  kind=bundle agent=implementer tier=standard model=claude-sonnet-5-5 effort=xhigh turns=13 minutes=5.8 input=26 cache_write=90618 cache_read=897836 output=11330
S2 dispatch 3  kind=bundle agent=implementer tier=strong model=claude-opus-5-5 effort=xhigh turns=57 minutes=47.9 input=114 cache_write=370808 cache_read=15518933 output=202086
```

Session Map пакета упаковывал bundle на target 600K: S1 ~500K, S2 ~600K, S3 ~480K, S4 ~120K.

### Dispatch records of package 017 (2026-11-08)

Дословно из Progress Log пакета 017 (agreed in 017, retired `6d855aa`): один bundle стандартного tier и два bundle tier strong для сравнения. Session Map паковал bundle на target 600K: S1 ~570K, S2 ~310K, S3 ~120K.

```
S3 dispatch 6  kind=bundle agent=implementer tier=standard model=claude-sonnet-5-5 effort=xhigh turns=26 minutes=5.9 input=52 cache_write=106022 cache_read=2217205 output=15831
S1 dispatch 1  kind=bundle agent=implementer tier=strong model=claude-opus-5-5 effort=xhigh turns=73 minutes=35.4 input=146 cache_write=317608 cache_read=15906721 output=145092
S2 dispatch 3  kind=bundle agent=implementer tier=strong model=claude-opus-5-5 effort=xhigh turns=98 minutes=30.8 input=198 cache_write=286277 cache_read=21778896 output=90990
```

S2 упакован почти вдвое меньше S1, а cache read у него на 37 % больше: 98 turns против 73.

## Why a large bundle costs more

Cache read одного dispatch ≈ 0,1 × Σ контекста по turns. Контекст, растущий до C за T turns, даёт ≈ 0,1 × C × T / 2. Два bundle'а вдвое меньше — по C/2 за T/2 turns каждый, в сумме ≈ 0,1 × C × T / 4: cache read вдвое меньше. Лишний dispatch стоит одну cache write overhead'а (1,25 × ~180K) плюс повторное чтение файлов.

Оценка на S6, не измерение: разбиение пополам снимает около половины из $37.04 cache read, лишний dispatch добавляет порядка $2–3 на Opus. Аргумент skill верен для wall-clock и неверен для стоимости.

## Action

Отдельный feature после tier-роутинга (agreed in 001, retired `54e44c7`): вывести долю окна из dispatch record'ов (`kind=bundle`, четыре суммы токенов), которые оркестратор пишет в Progress Log с этого feature, и переписать обоснование «Bundle target» в `plan-format.md`. Tier-роутинг и target меняются по отдельности, чтобы каждое изменение измерялось само по себе.

## Trigger

Dispatch records стандартного tier хотя бы с одного реального пакета. Без них новый target снова будет выведен из модели цен, а не из измерений.

Сработал: такие records есть в Progress Log пакета 010 (3 bundle стандартного tier, перенесены в §Measured выше; agreed in 010, retired `da087f4`) и 013 (6 bundle; пакет снят, его `tasks.md` достаёт `~/.claude/skills/speckit-retire/scripts/restore.sh 013`) и 017 (1 bundle стандартного tier, перенесён в §Measured выше; agreed in 017, retired `6d855aa`). Замечено 2026-11-08 при переводе шапки на `Closes when`, поэтому `Next actor` — `us`.
