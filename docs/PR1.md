# Сервис промокодов и четыре вида тестов

PR: https://github.com/olyamironova/yandex_qa_promo_code_service/pull/1

Base: main. Head: feat/pr6-promo-code-service.

Добавляет Service.apply, процентную и фиксированную скидки, ограничения периода, суммы, совместимости, общего лимита и повтора пользователя. Факт использования и счётчик сохраняются одной SQLite-транзакцией. Добавлены HTTP API, PricingAdapter и демонстрационная HTTP-заглушка.

Проверка этой версии: 33 метода (8 unit, 9 API, 7 contract, 9 system). Исходная история двух циклов Red → Green → Refactor сохранена в Git. Журнал переноса: docs/evidence/07-import-verification.log.

Во втором PR отдельно исправляется обработка неполных HTTP-ответов Pricing.
