# Завершающая проверка на документах проекта

2026-12-11. Production implementation:
`df2b059159e5b1d4a91874e78bb870bb5a6275b9`. После него в завершающем commit
изменены только тесты, документация и экспериментальные записи.
Проверка не повторяет сравнительный эксперимент.

Использованы два существующих примера проекта: `docs/examples/reporting-system.md`
и `docs/technical/evidence/example-live-audit/parts-i-ii.pdf`. Часть III с ожидаемой
архитектурой не является входом PDF-проверки. Копии исходных байтов:
[Markdown](sources/reporting-system.md.source) и [PDF](sources/parts-i-ii.pdf),
SHA-256 — в [manifest.json](manifest.json). Суффикс `.md.source`
сохраняет raw Markdown без применения правил оформления технической документации.

Запросы прошли через production `DocumentParser`, DI extraction context/policy,
`RequirementsExtractionAgent`, `StructuredOutputGenerator`, LangChain transport,
Pydantic decoder и `verify_result`. БД/HITL не использовались; их совместимость
проверяется отдельными integration/acceptance tests. Секреты в записи отсутствуют.

| Документ | Fragments | Окон | Вызовов | Input / output tokens | Кандидатов | Exact sources | LLM seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Markdown | 62 | 1 | 1 | 5750 / 3936 | 17 | 17/17 | 9.11 |
| PDF | 189 | 1 | 1 | 10954 / 5792 | 20 | 72/72 | 10.83 |

Gemini 3.1 Flash Lite, temperature 0.2, JSON text, context/input ceiling 1 048 576,
рабочий input cap 131 072, output 65 536, независимые лимиты, reserve 512,
response expansion 2, approximate 2 chars/token. Общий лимит — четыре обращения
на оба документа, израсходовано два. Network retries / corrections — 0 / 0.
Оба ответа — `finish_reason=stop`; исходные файлы после вызова проверены по hash.
Входной estimate planning — 11 059 / 19 361; таблица показывает реальный usage,
поэтому его нельзя смешивать с приблизительными оценками.

В обоих результатах выборочно сверены R-03 (30 дней по UTC, удаление до 00:05,
отказ от повторной доставки вне окна, очистка до открытия после восстановления)
и R-06 (пауза при неизвестном подразделении, уведомление, продолжение с необработанной
продажи и восстановление за 4 часа). Условия и исключения присутствуют в целых
формулировках. Это ручная выборочная проверка агентом, без независимого gold и
без P/R/F1. Полнота остальных кандидатов и качество произвольных BRD этим не доказаны.
Денежная стоимость не измерена; сохранены usage и длительности.

[recordings.json.gz](recordings.json.gz) содержит исходный parse, ContextPack,
профиль, версии pipeline, ответы с usage и mapped SourceRef. Offline replay
проверяет hashes, завершённость/схему, ownership mapping и точное наличие каждой
цитаты в raw fragment. Генерируемые UUID кандидатов исключены из сравнения.

```sh
uv run --locked --project backend python -m experiments.document_context.practical_replay
```

Для нового, отдельно разрешённого live-прогона необходимы переменные подключения
`SAA_LLM__BASE_URL`, `SAA_LLM__MODEL`, `SAA_LLM__API_KEY`. Он не нужен для приёмки
или CI и не должен перезаписывать зафиксированную запись:

```sh
uv run --locked --project backend python -m experiments.document_context.practical --output .build/new-practical.json
```

Профиль и общий лимит запросов зафиксированы в [practical.py](../practical.py).
Исследование закрыто согласно [ADR](../../../docs/technical/adr/0001-document-context.md).
