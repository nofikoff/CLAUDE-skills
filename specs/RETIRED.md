# Retired packages

Журнал жизненного цикла пакетов `specs/NNN-*`: строка = событие, состояние номера = его последнее событие, отсутствие номера в списке — активная работа. Строки только дописываются: по ним восстанавливается содержимое (`git checkout <Sha> -- specs/NNN-*`) и берётся следующий свободный номер feature.

События: `dissolved` — содержимое разложено по жанрам, ссылки переставлены; `retired` — каталог снят из дерева; `abandoned` — работа не будет сделана; `reopened` — каталог восстановлен. `Sha` у `retired` — состояние **до** удаления.

`Sha`, записанные до первого публичного commit этого репозитория, принадлежат приватной истории, которой здесь нет. `git checkout <Sha>` и `/speckit-retire --restore` работают у автора через remote `archive`, а в чужом клоне — нет.

| Num | Slug | Event | Sha | Release | MR | Note |
|-----|------|-------|-----|---------|----|------|
| 001 | tiered-subagent-routing | dissolved | - | - | - | контракты и замеры уже жили в docs/subagent-routing.md и agents/*.md; перенесены три provenance-ссылки |
| 001 | tiered-subagent-routing | retired | 54e44c7fbeddd44aa867f0773759ed618a5feaa1 | - | - | правила и инструменты, через release на production не идут — обе фазы одним commit |
| 002 | hypothesis-driven-review | dissolved | - | - | - | tooling package: dissolve and remove in one commit |
| 002 | hypothesis-driven-review | retired | 11b617b250c414cb216e1f7a32d6a09a98091079 | - | - | tooling package, no production release |
| 009 | landing-skill-skeleton | dissolved | - | - | - | tooling: dissolve and remove in one commit |
| 009 | landing-skill-skeleton | retired | 97c64f5c43292ce36e821a5a3d89f273ab6a0f3b | - | - | tooling package; no-refs gate overridden by the author's decision |
| 014 | review2-code-review-finder | dissolved | - | - | - | tooling: dissolve and remove in one commit; decision mechanics -> ADR-032, measurements -> docs/subagent-routing.md, trigger miss -> techdebt |
| 014 | review2-code-review-finder | retired | f276f4806b16754cd444c7b5f8c15f2b68ced1fc | - | - | tooling package, no production release |
| 015 | review2-escalation-trigger-computed | dissolved | - | - | - | tooling package, content already in ADR-034 and skills/review2 docs |
| 015 | review2-escalation-trigger-computed | retired | 5dc539b0498359123ffc64d57bef58f082e607cc | - | - |  |
| 016 | agent-usage-thresholds | dissolved | - | - | - | SC 5/6 met, 1 unmeasured (SC-001: no /orchestrate-plan run on an exhausted pool) |
| 016 | agent-usage-thresholds | retired | 5b2e46c45bd7981df0d7c97777b06bcd7a79dc34 | - | - |  |
| 003 | fix-hypothesis-verdicts | dissolved | - | - | - | SC 7/8 met, 1 not met (accepted: SC-004 — FR-008 cannot fail on old behaviour, FR-010 is prompt text); tooling: dissolve and remove in one commit |
| 003 | fix-hypothesis-verdicts | retired | 5020393de6ab144263fabe6b8a9f764334313814 | - | - | tooling package, no production release |
| 004 | adr-affects-selection | dissolved | - | - | - | SC 1/5 met, 3 unmeasured, 1 not met (SC-001 → techdebt unchecked-requirement-hypotheses); tooling: dissolve and remove in one commit |
| 004 | adr-affects-selection | retired | 8e3b3a087d2c629c846c0129057c2412caf369a5 | - | - | tooling package, no production release |
| 010 | landing-audit-mode | dissolved | - | - | - | SC 4/5 met, 1 unmeasured (SC-003: no PSI key, browser GA4 never run); SC-001 on nx-p audits, not example.com; tooling: dissolve and remove in one commit |
| 010 | landing-audit-mode | retired | da087f4b21bc4c90ce8d2a2b972044c4c7f6093d | - | - | tooling package, no production release |
| 008 | seo-core-mode | dissolved | - | - | - | SC 8/8 met; tooling: dissolve and remove in one commit; rejected alternatives -> ADR-040..044, contracts already in contract.md, modes/core.md, scripts |
| 008 | seo-core-mode | retired | b20f226dfb48b687eb9aded43b2f35b69d548a36 | - | - | tooling package, no production release |
| 011 | seo-audit-links | dissolved | - | - | - | SC 7/7 met (SC-006 on test-nx-p, not example.com); tooling: dissolve and remove in one commit; render and redirect-row decisions -> ADR-045, ADR-046; threshold bases -> checklist.md |
| 011 | seo-audit-links | retired | e81ff4a8b0a2acf7ebb76755c8dec4e70a28206d | - | - | tooling package, no production release |
| 012 | orchestrate-plan-resume | dissolved | - | - | - | SC 5/7 met, 2 unmeasured (SC-005: accepting a CONVERGENCE_GAP never ran live; SC-006: no scoped test_full, PARTIAL or agent death yet); T030 closed; tooling: dissolve and remove in one commit |
| 012 | orchestrate-plan-resume | retired | aadce1be3d9d9214ff71fb9438af6ac89dee769b | - | - | tooling package, no production release |
| 013 | seo-article-mode | dissolved | - | - | - | SC 7/7 met; T053-T073 -> docs/techdebt/2026-11-09-seo-article-mode.md (A-J), T067 dropped; working copy and two commits -> ADR-047; tooling: dissolve and remove in one commit |
| 013 | seo-article-mode | retired | 0ad7ff5996a9b4c71c33d7f9e7acc45c098714aa | - | - | tooling package, no production release |
| 007 | seo-map-mode | dissolved | - | - | - | SC 4/7 met, 3 unmeasured (SC-001, SC-006: headless model run; SC-003: three-in-one fixture only in acceptance); chain -> contract.md §Chain; decisions -> ADR-048, ADR-049, ADR-050; tooling: dissolve and remove in one commit |
| 007 | seo-map-mode | retired | 5bc043a97204695a5a5a5c1d126749400170c903 | - | - | tooling package, no production release |
| 006 | seo-domain-mode | dissolved | - | - | - | SC 2/5 met, 2 unmeasured (SC-001, SC-004: model behaviour), 1 not met (accepted: SC-003 superseded by 007 FR-020 chain); rejected alternatives -> ADR-051; tooling: dissolve and remove in one commit |
| 006 | seo-domain-mode | retired | d5e0ca422a17b20e6447498bd61e142c23247d1a | - | - | tooling package, no production release |
| 005 | seo-skill-skeleton | dissolved | - | - | - | SC 4/5 met, 1 unmeasured (SC-002: stub tool journal needs a headless claude -p run); TOP100 cost -> contract.md §Sources; ADR-013/014 Correction lines; tooling: dissolve and remove in one commit |
| 005 | seo-skill-skeleton | retired | e9fffe22865c3cf57aee7ed7342b936caa0f04e6 | - | - | tooling package, no production release |
| 017 | pre-spec-revision | dissolved | - | - | - | SC 4/5 met, 1 unmeasured (SC-001: no package created since the revision gate; quickstart §4 hand run not done); decisions -> ADR-052..055; bundle records -> techdebt bundle-size §Measured; dissolved before the 2026-11-16 postponement by the author's decision; tooling: dissolve and remove in one commit |
| 017 | pre-spec-revision | retired | 6d855aa00eebe0fe057fae9932cbde96854bfc62 | - | - | tooling package, no production release |
| 018 | review2-security-fix-closed-by-author-decision | dissolved | - | - | - | SC 4/4 met; decisions -> ADR-057; fields, transitions, notes -> hypotheses.md and review_run.py author_decision(); integration branch checked as local main (constitution I) by the author's decision; tooling: dissolve and remove in one commit |
| 018 | review2-security-fix-closed-by-author-decision | retired | 186ac16136166dd917e77ecc5d8bf14825d227bc | - | - | tooling package, no production release |
| 020 | seo-link-preview-audit | dissolved | - | - | - | SC 4/4 met (SC-002 on a local --host-map crawl of www, production answers the crawler 403); noindex -> contract.md §Layout; R3 -> IMAGE_HEAD_BYTES comment; tooling: dissolve and remove in one commit |
| 020 | seo-link-preview-audit | retired | 5c8c76a8e38744e6ef52dd8dafb5a792d6b9ed4f | - | - | tooling package, no production release |
| 021 | product-baseline-skill | dissolved | - | - | - | SC 8/8 met (unittest 2026-12-15: product-baseline 70, mobile-app 78, landing 181 OK); contracts → skills/product-baseline/references/contract.md §Knowledge files, §Script output |
| 021 | product-baseline-skill | retired | 89e2133f5e66f3542e42a63273897c4bb2bfb882 | - | - |  |
| 019 | review2-contract-seam | dissolved | - | - | - | SC 4/7 met, 3 unmeasured (SC-001 agent finding, SC-006 manual run, SC-007 timing not recorded); run.json contract block → skills/review2/references/common.md §Contract sibling |
| 019 | review2-contract-seam | retired | 91df552eefbe3a3c0428e83d22f3527b9186d2ee | - | - |  |
| 022 | public-repo-release | dissolved | - | - | - | SC 5/7 met (001, 003, 005, 006, 007 on the fresh-clone check 2026-12-18); SC-002 settled by the final clone review; SC-004 unmeasured — the author's own operations; retired before publication by the author's decision 2026-12-18 |
| 022 | public-repo-release | retired | 95d546ee4248cc6b1a1a26a38a81294e4d328cca | - | - |  |
