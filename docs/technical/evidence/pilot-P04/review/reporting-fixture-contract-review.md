# Независимая адаптация reporting fixture

Минимально корректно расширить статическую fixture с11 до **45 настоящих source-backed records**: сохранить прежние11 и добавить34 содержательных фрагмента полного markdown. Полный источник имеет62 fragments:11 уже покрытых,8 заголовков,8 table-syntax,35 прочих; из последних только строка3 административная. Точная инвентаризация сохранена в [JSON](reporting-fixture-contract-review.json).

Нужен явный administrative manifest для заголовков, parser headers и строки3, с current schema fields. Нельзя объявлять metadata весь остаток. Production validation/бюджеты не меняются; legacy response path остаётся прежним.

Сверять каждый record по точному составу category/original/normalized/quote и source identity, cardinality/уникальности. Текущий expected[code] сломается при нескольких code=None; использовать составную идентичность. Literal11 меняется на точный состав45, source checks — на точные distinct pins. Объекты остаются пустыми, остальные history/version/task/idempotence проверки сохраняются.

Ещё одна обязательная адаптация helper: current compact wire опускает original_text при равенстве normalized_text. ReportingQuestionHandler должен читать effective original по контракту; иначе вопрос R01 молча исчезнет. explicit_fact уже выбирает R01 и устойчив.

Подмножество11 потребовало бы нового import contract, поскольку import-analysis импортирует весь run; это не минимальное исправление. Fake подтверждает транспорт/хранение/контракт, не качество семантики модели.
