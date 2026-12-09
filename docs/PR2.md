# Обработка оборванных ответов Pricing

PR: https://github.com/olyamironova/yandex_qa_promo_code_service/pull/2

Base: feat/pr6-promo-code-service. Head: fix/pricing-incomplete-responses.

Если Content-Length не совпадал с длиной ответа, адаптер мог принять неполное HTTP-сообщение за успешное. Обрыв chunked-ответа приводил к необработанному IncompleteRead и закрытию соединения с клиентом API.

Теперь неполный ответ отклоняется с 502 PRICING_BAD_RESPONSE. Счётчик и журнал не меняются; после восстановления провайдера следующий запрос проходит.

Проверка: пять новых методов C8–C10 и S10–S11; все 38 методов проходят. Red: 1e834b3, Green: d42d329. Логи: docs/evidence/08-pr2-red.log и docs/evidence/09-pr2-green.log. Проверены корректная длина как положительный контроль, неполное тело, оборванный chunked-ответ, предел размера, отсутствие побочных эффектов и восстановление.

Сначала слить PR № 1, затем изменить base этого PR на main. Реальный Pricing Service не проверялся.
