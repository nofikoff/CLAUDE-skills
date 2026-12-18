# ADR-030: A generated image is only an illustration; a diagram is layout and evidence is the author's own capture

- **Affects:** skills/seo/scripts/draft_file.py · skills/seo/references/article-form.md · skills/seo/references/contract.md · skills/seo/references/modes/article.md
- **Related:** [specs/013-seo-article-mode](../../specs/013-seo-article-mode/spec.md) · [ADR-015](adr-015-practice-knowledge-from-per-page-interview.md)

> Correction 2026-11-09: пакет specs/013-seo-article-mode снят — agreed in 013, retired `0ad7ff5`; ссылка Related ведёт в историю git (`restore.sh 013`).

## Context

Модели Nano Banana рисуют что угодно, в том числе то, что выглядит как снимок интерфейса или схема. Блок «Как сделано» страницы утверждает, что автор прошёл путь сам, а Google просит для этого «evidence of the work involved, such as photographs»; разбор — [research/2026-11-04-article-page-elements.md](../../skills/seo/references/research/2026-11-04-article-page-elements.md).

## Decision

Генерируется только иллюстрация (вступление, обложка, превью); схема делается вёрсткой, а доказательство — снимок или фото автора с источником `manual <дата>`.

## Consequences

- Positive: три вида проверяются механически: вид, источник, промпт и место картинки в черновике (`check-draft`); скилл API генерации не вызывает, промпт показывает автору, генерирует он.
- Negative: схема стоит работы вёрсткой вместо одного промпта; иллюстрация смысла в тело статьи не несёт.
- **Rejected: сгенерированная схема.** Текст на картинке у Gemini требует отдельного шага — сначала сгенерировать текст, потом просить картинку с ним, — а схема это данные: верность подписей и связей на растровой картинке нечем проверить.
- **Rejected: сгенерированное доказательство, например «как выглядел бы экран».** Это подделка опыта, на который ссылается страница; Google просит доказательство собственного опыта, а не его изображение.
