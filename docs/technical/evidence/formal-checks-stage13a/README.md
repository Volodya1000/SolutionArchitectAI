# Проверки A-07: галерея шага 13a

Малый ручной синтетический сценарий сохранён через публичный workflow в настоящих
PostgreSQL, Git и FileStorage; схема построена PlantUML. Профиль — `fake-chat` с
фиксированным учебным ответом. Это приёмка интерфейса и серверных переходов,
а не оценка проектирования реальной моделью или готовности архитектуры.

В учебном графе готовность `Output` — 06:30 при явно объявленном пределе 06:15 UTC,
день 0. Журнал содержит 14 результатов: 8 пройдено, 1 нарушение, 2 неприменимы,
3 не проверены. Роли и условия явно заданы в загруженной учебной политике.
Покрытие подтверждается человеком отдельно от формальных исходов. Загруженный
учебный протокол находится вне `Model.sources`; его байты
сверены с сохранённым SourcePin. Он не является замером N01 реального продукта.
Исходный риск принятого анализа остаётся **OPEN** после отдельной проверки человеком.

| Состояние                                 | 1440×900, светлая                                        | 1440×900, тёмная                                        | 390×900, светлая                                        | 390×900, тёмная                                        |
| ----------------------------------------- | -------------------------------------------------------- | ------------------------------------------------------- | ------------------------------------------------------- | ------------------------------------------------------ |
| Сводка A-07                               | [Открыть](summary-1440-light.png)                        | [Открыть](summary-1440-dark.png)                        | [Открыть](summary-390-light.png)                        | [Открыть](summary-390-dark.png)                        |
| Полный журнал                             | [Открыть](full-journal-1440-light.png)                   | [Открыть](full-journal-1440-dark.png)                   | [Открыть](full-journal-390-light.png)                   | [Открыть](full-journal-390-dark.png)                   |
| Нарушение и основание                     | [Открыть](violation-1440-light.png)                      | [Открыть](violation-1440-dark.png)                      | [Открыть](violation-390-light.png)                      | [Открыть](violation-390-dark.png)                      |
| Новый план и прежние результаты           | [Открыть](current-stale-plan-1440-light.png)             | [Открыть](current-stale-plan-1440-dark.png)             | [Открыть](current-stale-plan-390-light.png)             | [Открыть](current-stale-plan-390-dark.png)             |
| Устаревшее ручное решение                 | [Открыть](current-stale-manual-1440-light.png)           | [Открыть](current-stale-manual-1440-dark.png)           | [Открыть](current-stale-manual-390-light.png)           | [Открыть](current-stale-manual-390-dark.png)           |
| Исторический исходный запуск              | [Открыть](historical-origin-check-1440-light.png)        | [Открыть](historical-origin-check-1440-dark.png)        | [Открыть](historical-origin-check-390-light.png)        | [Открыть](historical-origin-check-390-dark.png)        |
| Область ручного покрытия                  | [Открыть](manual-coverage-1440-light.png)                | [Открыть](manual-coverage-1440-dark.png)                | [Открыть](manual-coverage-390-light.png)                | [Открыть](manual-coverage-390-dark.png)                |
| Явное подтверждение покрытия              | [Открыть](manual-coverage-confirmation-1440-light.png)   | [Открыть](manual-coverage-confirmation-1440-dark.png)   | [Открыть](manual-coverage-confirmation-390-light.png)   | [Открыть](manual-coverage-confirmation-390-dark.png)   |
| Сохранённое покрытие и автор              | [Открыть](saved-human-coverage-1440-light.png)           | [Открыть](saved-human-coverage-1440-dark.png)           | [Открыть](saved-human-coverage-390-light.png)           | [Открыть](saved-human-coverage-390-dark.png)           |
| Выбор загруженного протокола              | [Открыть](risk-verification-1440-light.png)              | [Открыть](risk-verification-1440-dark.png)              | [Открыть](risk-verification-390-light.png)              | [Открыть](risk-verification-390-dark.png)              |
| Явная проверка допущения                  | [Открыть](risk-verification-confirmation-1440-light.png) | [Открыть](risk-verification-confirmation-1440-dark.png) | [Открыть](risk-verification-confirmation-390-light.png) | [Открыть](risk-verification-confirmation-390-dark.png) |
| Проверка человеком и исходный риск OPEN   | [Открыть](saved-human-risk-1440-light.png)               | [Открыть](saved-human-risk-1440-dark.png)               | [Открыть](saved-human-risk-390-light.png)               | [Открыть](saved-human-risk-390-dark.png)               |
| Недоступный снимок без подстановки        | [Открыть](unavailable-snapshot-1440-light.png)           | [Открыть](unavailable-snapshot-1440-dark.png)           | [Открыть](unavailable-snapshot-390-light.png)           | [Открыть](unavailable-snapshot-390-dark.png)           |
| Сохранённая ошибка подготовки             | [Открыть](retained-failure-1440-light.png)               | [Открыть](retained-failure-1440-dark.png)               | [Открыть](retained-failure-390-light.png)               | [Открыть](retained-failure-390-dark.png)               |
| Дочернее исправление с прежним основанием | [Открыть](bound-child-correction-1440-light.png)         | [Открыть](bound-child-correction-1440-dark.png)         | [Открыть](bound-child-correction-390-light.png)         | [Открыть](bound-child-correction-390-dark.png)         |

Нижняя часть длинного мобильного журнала: [светлая](full-journal-end-390-light.png),
[тёмная](full-journal-end-390-dark.png). Четыре исхода доступны без фильтра,
включая пройденные и неприменимые проверки.

Переходы одного снимка: [загруженный источник](pinned-real-uploaded-source-390-dark.png)
→ [предмет на настоящей схеме](pinned-model-subject-390-dark.png)
→ [закреплённое обсуждение](pinned-check-discussion-390-dark.png)
→ [запрос исправления](bound-fix-request-390-dark.png)
→ [готовый diff](saved-bound-fix-review-390-dark.png).
Предложение рассмотрено и затем отклонено: [агрегированная квитанция](bound-fix-proposal.json).
Каноническая модель и Git после отказа [не изменились](after-state.json).

История V2 и унаследованное устаревшее покрытие V3 сняты **до** нового запуска.
Ручные решения сохраняют ревизии предметов, автора, время и исходное основание:
[покрытие](manual-coverage.json), [проверка допущения](risk-verification.json).
Предыдущее неудачное предложение осталось [неизменяемым](retained-failure.json);
его служебная диагностика раскрывается отдельно. Дочерняя форма получает прежний
контекст обсуждения и не предлагает перепривязать требование или вид.

Выполнены шесть сценариев Playwright целевыми прогонами. Проверены Enter/Escape,
Space для явного подтверждения, сохранение URL/снимка, повтор реального 404 без
подстановки текущих строк, axe и отсутствие прокрутки всей страницы в обеих темах.
[Дополнительный readonly проход](read-only-observations.json) проверил сохранённые
решения, ошибку и дочернюю форму без архитектурных команд.
[Независимые наблюдения root](independent-observations.json) и его снимки
[1440, светлая](independent-summary-1440-light.png),
[390, тёмная](independent-violation-390-dark.png) подтверждают 14 строк,
четыре исхода, клавиатуру, axe и отсутствие неожиданных записей.

Для нового изолированного сценария, подготовленного backend через публичный flow:

```bash
SAA_APP_URL=http://127.0.0.1:18151 \
STAGE13A_DISPOSABLE_RUNTIME=1 \
STAGE13A_SCENARIO_MANIFEST=/path/to/fresh-manifest.json \
PLAYWRIGHT_EXECUTABLE_PATH=/usr/bin/chromium \
pnpm --dir frontend exec playwright test e2e/formal-checks.spec.ts
```

Первый сценарий требует сохранённого устаревшего журнала до нового запуска;
повтор всего файла требует нового подготовленного manifest. Тестовые HTTP-boundary
изображения в эту галерею не включены. JSON содержит только реквизиты, счётчики
и наблюдения; полные тексты источников, модели и запросов не публикуются.
Архив удалённых требований и рисков,
неопределённые команды и запрет перепривязки дополнительно проверены компонентно.

[Сценарий](scenario.json) · [последний запуск](manifest.json) ·
[исходная история](history.json) · [версия runtime](runtime-observations.json).
Реквизиты явно отмечают авторский WIP контекста данных и ответа учебного
провайдера. Эти экраны зафиксированы до
интеграции последующего рефакторинга backend; они не подменяют приёмку новой
композиции. Репрезентативные 11 правил / 35 условий и real HITL wire gate,
смысловое ревью и итоговое согласование этим малым сценарием не подтверждены.
