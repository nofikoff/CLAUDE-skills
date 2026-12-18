# Product baseline checklist

Fixture: a small checklist with the grammar of the real one, so status and kickoff output stays fixed.

## Profile questions

| flag | question | yes means |
|---|---|---|
| consumers | Есть ли пользователи-потребители? | продукт продаётся частным лицам |
| eu | Есть ли пользователи в ЕС? | продукт доступен жителям ЕС |
| paid | Платный ли продукт? | есть платный тариф |
| micro | Микропредприятие ли компания? | меньше 10 человек и оборот не больше €2M |
| mobile | Есть ли мобильное приложение? | нативное приложение есть или планируется |
| landing | Есть ли посадочная страница? | есть маркетинговая страница |

## Items

### feedback

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| feedback.1 | Пункт «Сообщить о проблеме» на каждом экране | all | foundation | high — без него пользователю некуда написать | client | page | SRC-A |
| feedback.2 | Форма на экране ошибки | all | launch | medium — отчёт связан с ошибкой | client | code | SRC-A |

### billing

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| billing.1 | ЕС: кнопка отказа от договора | eu+consumers+paid | foundation | high — требование действует | author | page | SRC-B, law:eu-withdrawal |
| billing.2 | Причина вывода: требование поглощено billing.1 | all | retired | low — выведен | author | owner | SRC-B |
| billing.3 | Доступность пути покупки | paid+!micro | launch | medium — EAA | client | page | SRC-B |

### email

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| email.1 | Адрес поддержки в карточке магазина | mobile | launch | medium — правило магазина | /mobile-app store android | dashboard | SRC-A |
