# Проверка подготовки демонстрации этапа 6A

Код: `d94ca7c1f6eba74689b473d55db831dfe4c05309`.
База: `0540dca07cba229d81d8f190b73305bd38421787`.
[Машинный отчёт](design-demo-preparation-2026-12-01.json) ·
[Повторяемая команда стенда](../design-demo.md).

Команда `python -m tools.design_demo prepare --frontend-url http://localhost:3000`
выполнена дважды на собственной базе `saa_design_demo_final`, настоящих
PostgreSQL/Git/file storage и управляемом fake endpoint. Первая подготовка прошла
публичные upload → extraction/clarification → import-analysis → импорт каталога
→ публикацию 4B → создание чата. Зафиксированы четыре обращения fake-модели.

Оба запуска напечатали чат
`8881752e-b9cd-4f75-93ad-6b94d4f7b4cc`, документ
`707f9400-d1c7-4e5e-adfd-fa7a820101ae`, анализ
`fd3ab0ce-75ff-4f61-bfd2-f840cf954733` / cycle 0, V2,
digest `1f86e863ef89a088c5ab3a125718b0f94505b96a939b4e9e231fe5675db4fc87`
и HEAD `9239bcffd7e7046f45ce435f1fc593a3bd13f362`.
Повтор выполнил только три GET, без запуска worker recovery и новых обращений
модели. Общая тестовая база `saa_stage6_test` не изменялась.

Отдельное чтение через настоящий ProposalPreflight подтвердило immutable
analysis binding, выбранную редакцию R-01, registry и доступность оригинальных
bytes/parse всех фактических pins. Пакет содержит 22 aliases. Приблизительный
счётчик для полного prompt/schema и двух correction reserves дал 40994 токена;
у явно выбранного fake-профиля 65536/4096 доступно 61184 входных токена. Это
оценка настроенного счётчика, а не usage настоящей модели.

Выполнены четыре адресных unit-теста, строгий Mypy, Ruff lint/format с backend
config, Pylint, cognitive complexity, Bandit и markdownlint. Unit-тест повторного
prepare использует HTTP boundary stub с уже изменённым после решения черновиком
и подтверждает исключительно GET без сброса его версии и решений.

Путь предложения в браузере и смысловая приёмка настоящей LLM в этой проверке
не выполнялись. Отчёт не заменяет их и не содержит человеческого вердикта.
