# Аудит инвариантов и моделей backend SolutionArchitectAI

Дата: 11 декабря 2026 года. Репозиторий: Volodya1000/SolutionArchitectAI. Ветка PR #70: refactor/backend-architecture. Проверенный коммит: **45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9**. Сравнение с базой: 1c6bb90f1132b6beee4067f613a3719e0f1c9409.

## Вывод

Бэкенду полезен следующий целевой рефакторинг: усиление инвариантов значений, явное представление результатов и жизненных циклов, отделение бизнес-состояния от плоских DTO. Наиболее заметный кандидат — ProposalView: 45 полей, объединяющих несколько стадий и обязанностей. Важные более компактные кандидаты — ArchitectureOperation, TaskBinding и DesignPreview: число полей умеренное, но допустимы противоречивые сочетания.

Уже есть хорошая основа: frozen dataclasses, tuple-коллекции, чистые преобразования, явные проверки переходов, транзакции, блокировки, повторная проверка источников и кандидатов. Основная слабость — многие гарантии держатся на дисциплине вызывающего кода, а сам объект и его восстановление из JSON их не обеспечивают.

Подтверждены пробелы проверки импортируемых моделей, несовместимые проверки бюджетов конфигурации и пользовательский текст, который проходит DTO, но отвергается адаптером PostgreSQL. Для большинства остальных замечаний доказана возможность построить противоречивый объект или восстановить его из JSON; не доказано, что обычный HTTP-сценарий сейчас создаёт такое состояние.

Основные найденные слабости существовали до PR #70. Ключевые определения моделей и конфигурации не изменены относительно базы; пропуски доменной валидации присутствовали и в прежнем validation_v11.py. Это аудит всей текущей архитектуры состояний, а не перечень регрессий данного PR.

Полное исследование начато на d2ec407. Во время работы ветка обновилась до 45ec4a8; все восемь изменившихся исходных файлов дополнительно просмотрены, инвентаризация обновлена, все три набора воспроизведений и 51 unit-тест повторены на 45ec4a8. Обновление DOCX-парсера не устранило и не изменило перечисленные находки.

## 1. Объём и методика

Статическая инвентаризация охватила все **547 Python-файлов** в backend/src/solution_architect_ai, включая инициализаторы и миграции: **45 743 строки**, **779 объявлений классов**. По AST найдено 277 классов Pydantic и их наследников, включая базовые классы и настройки; 170 dataclasses, из которых 161 объявлен frozen. В Domain — 55 dataclasses, все frozen, ни у одного нет `__post_init__`.

Эти числа описывают код, но не являются оценкой качества. Валидаторы могут находиться в отдельных функциях; отсутствие `__post_init__` само по себе не дефект. Количество полей в таблицах означает поля, объявленные непосредственно в классе, без методов и ClassVar model_config.

После общей инвентаризации предметно прослежены Domain и codec, входные/LLM/контекстные модели, publication/proposal/task/extraction/clarification lifecycle, SQL mapping и ограничения БД, настройки и DI, существенные ingress/storage/LLM/Git-проверки. Полный перечень объявлений содержится в model-inventory.csv, полная AST-инвентаризация — в class-census.json.

Выполнены локальные пробы на **Python 3.13.5, Pydantic 2.14.4, SQLAlchemy 2.1.9, psycopg 3.3.9**. Python соответствует требуемой ветке 3.13, библиотеки закреплённым версиям проекта. Пройдены **51 существующий unit-тест** из пяти файлов, перечисленных ниже. Полный CI, HTTP-сервер и PostgreSQL для этого исследования не запускались. Исходники репозитория не изменялись.

## 2. Принципиальная граница: черновик может быть ошибочным

[Контракт черновиков](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/docs/technical/architecture-drafts.md) специально разрешает сохранять структурно ошибочные кандидаты и исходные повреждённые JSON-байты, показывать диагностику и исправлять модель следующими командами. [ArchitectureService](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/services/architecture_service.py) реализует это в import_draft и edit.

Поэтому нельзя добавить в ArchitectureModel.`__post_init__` требование полной согласованности всех связей и считать задачу решённой. Это разрушит редактор ошибочных черновиков.

Нужны разные гарантии:

1. Raw input / editable candidate: может содержать ошибки и сохраняет исходный ввод.
2. Локальные value objects: положительная revision, согласованный диапазон, бюджет или неизменяемая полная ссылка.
3. ValidatedArchitectureModel: результат проверки целого графа и его инвариантов, без ложного valid=true.
4. Проверенные данные конкретного сценария: источники существуют, доступ разрешён, Git HEAD соответствует ожидаемому, reviewed candidate не изменился.

Проверки третьего уровня требуют целого агрегата. Четвёртого — репозитория, текущего состояния и I/O. Конструктор маленького value object не заменяет их.

## 3. Подтверждённые пробелы в проверках

### A1. Неположительные ревизии объекта, связи и решения считаются валидными

**Приоритет: высокий среди локальных исправлений.**

В [model.py](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/model.py) ArchitectureObject, Relationship и Decision используют revision: int. [catalogue.py](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/runtime_validation/catalogue.py) проверяет revision >= 1 только у Requirement и ArchitectureRule.

Пробы через настоящий encode_model → decode_model → validate_model:

| Значение | Фактическая проверка |
| --- | --- |
| ArchitectureObject.revision = -1 | valid=true, issues=[] |
| Relationship.revision = 0 | valid=true, issues=[] |
| Decision.revision = 0 | valid=true, issues=[] |
| Requirement.revision = -1 | Корректно отклоняется |

Это противоречит проверке ссылок: SubjectRef/EntityRevision должны ссылаться на положительную ревизию. У объекта с отрицательной текущей revision фактически нельзя сформировать корректную ссылку по установленным правилам. Импорт использует тот же валидатор; registry не добавляет отсутствующую проверку этих трёх классов.

Рекомендация: общий инвариант положительной ревизии для всех ревизируемых сущностей и ссылок. Для импортируемого кандидата — явная диагностика; для доверенного внутреннего значения — валидирующий конструктор или value object. NewType без проверки обеспечит только статическое различение типов.

### A2. Проверка уникальности UUID не охватывает пересечение визуальных элементов и runtime-каталогов

**Приоритет: высокий среди локальных исправлений.**

[StructureValidator](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/validation.py) собирает идентификаторы объектов и элементов видов. Однако runtime [catalogue.py](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/runtime_validation/catalogue.py) создаёт новый набор seen только из шести корневых коллекций и проверяет относительно него requirements/rules/checks. Визуальные node/edge/reference/group IDs туда не попадают.

Проба ViewNode.id == CheckResult.id проходит с valid=true. Контроль ArchitectureObject.id == CheckResult.id корректно получает duplicate_id. Между тем [architecture_identifiers](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/operations.py) уже определяет общий набор для runtime и visual IDs.

Рекомендация: один согласованный реестр идентичности для всех категорий, которым по контракту запрещено делить UUID. Сохранить порядок диагностики. Не расширять правило на любой UUID любого поля: ссылки и идентификаторы владельцев имеют другую семантику.

Пользовательский сбой из-за этой коллизии отдельно не воспроизводился; доказан пропуск структурного инварианта.

### A3. Численные ограничения и состояния ослабевают в доменных снимках

В [RequirementCoverage](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/requirements.py) допустима комбинация complete=true, total_fragments=-1, processed_fragments=999. Полная модель после JSON round-trip тоже получает valid=true. Статус Requirement='impossible_status' также принимается.

Для coverage нужны как минимум неотрицательные счётчики и processed <= total. Значение complete должно следовать реальной семантике полноты, а не задаваться независимо без проверки. Для закрытых словарей статусов нужны согласованные enum/literal или валидаторы; сначала надо подтвердить допустимый набор и требования совместимости исторических снимков.

RendererProfile.scale=-42 тоже проходит, хотя View.scale проверяется. Это более низкий приоритет: текущий backend-рендеринг не показал использования renderer.scale, реальный дефект отображения не воспроизведён.

### A4. Валидная конфигурация LLM может описывать невозможный бюджет

[LLMSettings](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/config/models.py) требует output_limit < context_window, но не согласует эти значения с service_tokens. [ContextPolicy](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/internal/context/context_models.py) дополнительно требует output_limit > service_tokens и context_window > output_limit + service_tokens.

Обе настройки успешно создаются, но затем отвергаются ContextPolicy:

```python
LLMSettings(context_window=512, output_limit=500, service_tokens=256)
LLMSettings(context_window=4096, output_limit=128, service_tokens=256)
```

[DI extraction](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/di/providers/extraction.py) напрямую строит строгую policy из этих настроек. Поэтому ошибка появляется при сборке рабочего сценария, потенциально во время startup recovery для существующей задачи, вместо ранней понятной ошибки конфигурации.

Рекомендация: общий проверяемый контракт бюджета, используемый на соответствующих границах. Если общий профиль и extraction имеют разные требования, выразить различие явно, но проверить совместимость настроек со всеми включёнными потребителями.

### A5. Входной текст чата проходит DTO, но несовместим с PostgreSQL TEXT

[Text и ChatTitle](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/models/inbound/chat_dto.py) допускают U+0000. StartRun.content и ChatCreate.title принимают JSON-строку с экранированным \u0000. [SqlAlchemyChatStore](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/persistence/store.py) передаёт её в текстовое поле без дополнительной проверки.

Реальный psycopg StrDumper отвергает полученную строку: DataError: PostgreSQL text fields cannot contain NUL (0x00) bytes. Полный HTTP-запрос не выполнялся; нештатный ответ сервера выводится из пути передачи и обработки исключений.

Рекомендация: переиспользуемая проверка для конкретных пользовательских текстовых полей, сохраняемых в PostgreSQL TEXT. Отклонять неподдерживаемый символ как ошибку запроса. Не применять запрет ко всем DTO: raw_json черновика обязан сохранять произвольные исходные байты. Не удалять символы молча.

## 4. Объекты, которым не хватает гарантий согласованности

### B1. ProposalView — основной кандидат на разделение внутреннего состояния и внешнего DTO

[ProposalView](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/models/inbound/proposal_models.py) содержит **45 полей**, из них 20 объявлены как допускающие None. Здесь одновременно identity/scope, исходная база, генерация, результат/кандидат, уточнение, принятие, аудит, устаревание и действия интерфейса.

Валидатор проверяет две связи: clarification не совмещается с candidate/rationale/alternative; accepted_version и accepted_digest задаются парой. Он не требует receipt и audit при status=ACCEPTED.

Проверено на штатной fixture:

- ready_view.with_status(ACCEPTED) создаёт accepted без accepted_version, accepted_digest и decision_actor_id;
- последующее view.accepted_version=-3 разрешено и обходит даже имеющуюся проверку парности;
- [proposal_acceptance.py](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/internal/architecture/proposals/proposal_acceptance.py) использует model_copy(update=...) для ACCEPTED и STALE.

Это не доказательство принятия пустого предложения через API. Текущий сервис проверяет переход, права, reviewed candidate, базу, digests, diff и использует транзакцию. Уязвимым для ошибок сопровождения остаётся сам контракт состояния.

Рекомендация: внутри — identity + basis + outcome + decision/acceptance receipt. Внешний плоский ProposalView сохраняется mapper-ом. Уже существующие ProposalIdentity/ProposalBasis/ProposalDecisionAudit дают естественные границы, но сейчас они расплющиваются обратно.

Вместо общего with_status(any_status) для значимых переходов нужны операции accept(receipt, audit), reject(audit), finish_generation(result), fail(reason), supersede(...), возвращающие целиком согласованный объект. Это могут быть методы или чистые функции. Механические 12 подклассов на все enum-значения не обязательны.

### B2. ArchitectureOperation: durable journal допускает completed + pending

[ArchitectureOperation](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/models/outbound/publication_models.py) — frozen dataclass с независимыми stage/outcome/recovery_status/inputs_ready/frozen/result/error.

Проба stage=COMPLETED, outcome=PENDING, result=None, error=None проходит настоящий [operation_value](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/persistence/architecture/operation_store.py), если JSON и столбцы согласованы. Затем replay_result отвечает publication_pending. При этом pending recovery queries исключают completed.

Это может превратить внутреннюю ошибку writer-а в запись, которая считается завершённой, но не имеет воспроизводимого результата. Текущего production writer-а, который создаёт эту комбинацию, не обнаружено.

Нужны инварианты терминального состояния и переходы prepare/freeze/mark_published/succeed/reject. При восстановлении из journal проверять не только равенство копий полей, но и смысл сочетания. Существенные ограничения можно подкрепить DB CHECK после анализа существующих записей.

Нельзя запрещать легитимные исключения: CREATE_TASK_BRANCH не требует FrozenCommit; ранний конфликт публикации может не иметь выбранной draft revision; успешно опубликованная операция может одновременно требовать reconciliation из-за последующего внешнего HEAD.

### B3. TaskBinding READY без Git-привязки

[TaskBinding](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/models/inbound/task_models.py) допускает READY при branch_ref/base_main_sha/head_sha=None. Состояние проходит и TypeAdapter JSON round-trip.

Объект приходит прямо из ORM. Следующие потребители вынуждены проверять и git_state, и все связанные поля; публикация местами использует branch_ref or empty string. Штатный preflight защищает сценарий, но именованное состояние READY не несёт ожидаемой гарантии.

Рекомендация: ReadyGitBinding с обязательными branch/base/head либо проверка их согласованности в конструкторе/factory. Отделить неизменную task/workspace/repository identity от меняющегося состояния Git. Совпадение с фактическим HEAD и права остаются проверками сценария.

### B4. DecisionResult и AnalysisAnswer смешивают ответ, допущение и разрешение допущения

[DecisionResult](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/models/inbound/clarification_models.py) и [AnalysisAnswer](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/domain/architecture/analysis.py) имеют по 21 полю. assumption, risk_id и поля разрешения независимо nullable; доменный kind/resolution — строки.

Обе формы допускают kind=assumption, assumption=None, resolution=confirmed, resolved_by/resolved_at=None. Доменный снимок с корректной ссылкой на вопрос получает valid=true. Входной AnswerClarification уже требует соответствия kind и assumption, но эта гарантия теряется в выходной/доменной модели.

Текущий answer/resolve writer согласует поля внутри транзакции; proposal preflight сверяет imported analysis с замороженным серверным анализом. Обход этих защит не доказан.

Рекомендация: identity/authorship + AnswerContent или AssumptionContent + Resolution с целостным ResolutionAudit. Чистая операция разрешения возвращает согласованные новые decision/risk, а store сохраняет их атомарно. Плоский формат API и сохранённых снимков можно оставить через явное отображение.

### B5. DesignPreview может быть READY без результата

[DesignPreview](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/internal/models/design_preview_models.py) содержит всего 10 полей, но конструкция DesignPreview(READY) оставляет candidate/candidate_digest/review_digest=None.

Это показывает, почему число полей не главный критерий. Нужны типизированные варианты результата или фабрики с проверкой: готовый кандидат, уже учтённое решение, необходимость входных данных, ошибочный кандидат.

Штатные producers сейчас согласованы. INVALID иногда должен сохранять кандидат и diff для диагностики; ALREADY_ACCOUNTED может не иметь нового review_digest. Эти случаи нельзя потерять упрощённым валидатором.

### B6. Frozen Pydantic-модель может потерять инвариант из-за list

[DesignRecord/DesignClaim](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/internal/models/design_agent_models.py) используют frozen=True, но evidence — list с min_length=1.

Проверено:

```python
claim = DesignClaim(statement="valid", evidence=[DesignCitation(ref="S1", quote="valid")])
claim.evidence.clear()  # разрешено; evidence теперь []
assert DesignClaim.model_validate(claim) is claim  # по умолчанию инвариант не перепроверен
```

Production-мутации этих списков после validation не обнаружены. Это реальная слабость представления, а не продемонстрированное искажение работающего pipeline.

Для immutable outcomes подходят tuple и неизменяемые вложенные значения. При переходе нужно сохранить JSON arrays, native LLM schema и strict JSON parsing. Общий DTO не стоит замораживать глобально: extraction/clarification используют рабочие копии с осмысленной фазой сборки.

В Python frozen dataclass запрещает обычное присваивание полей, но не валидирует аннотации и не гарантирует транзитивную неизменяемость. Pydantic model_copy(update=...) не валидирует обновления. Это документированное поведение, а не ошибка библиотек:

- <https://docs.python.org/3.13/library/dataclasses.html>
- <https://docs.pydantic.dev/latest/api/base_model/>
- <https://docs.pydantic.dev/latest/api/config/>

### B7. SQL scalar columns и JSON snapshot не везде проверяются как одно состояние

[proposal_record](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/persistence/proposals/mapping.py) парсит view_json и command_json без сверки proposal_id/task_id/chat_id/state с колонками. Проба SQL cancelled/idA + JSON ready/idB восстанавливает ready/idB без ошибки.

Разные методы читают разные копии истины: progress — scalar state, get — JSON view, finish принимает решение по scalar state. Похожая граница есть у extraction snapshot. Ошибка существующего writer-а, создающая расхождение, не доказана.

Рекомендация: выбрать семантическое состояние, вторую форму считать индексируемой проекцией; проверять идентичность и согласованность на hydrate/write и выдавать StoredDataCorrupt при расхождении. Уже есть локальные образцы: [sketches.py](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/persistence/sketches.py) и частично operation_value.

Дублирование индекса в SQL само по себе оправдано. Не нужно убирать полезные индексируемые поля только ради отсутствия копий.

## 5. Какие крупные модели менять

| Модель | Полей | Решение |
| --- | ---: | --- |
| ProposalView | 45 | Главный кандидат: внешняя карточка стала внутренним состоянием всего процесса |
| DecisionResult | 21 | Разделить content variant и resolution audit |
| AnalysisAnswer | 21 | Та же задача на уровне замороженного анализа |
| SourcePin | 19 | Композиция document identity, evidence, parse identity, display metadata, verification |
| ModelDocument | 18 | Формат сериализации; не дробить только из-за ширины |
| AnalysisQuestion | 17 | Рассмотреть current content, prior basis/fingerprints и mandatory conflict state |
| ClarificationQuestion | 17 | Аналогично; учесть рабочую фазу merge/planning |
| CheckResult | 17 | Рассмотреть input identity, validator identity, result/freshness; не обязательная срочная переделка |
| ArchitectureModel | 16 | Обоснованный агрегат коллекций; оставить, усилить границы validation |
| DiscussionView | 16 | Внутри typed discussion subject; flat API оставить mapper-ом |
| DesignContext | 13 | Обоснованный контекст; контролировать согласованность model/selection/manifest/digest |
| AnalysisSnapshot | 13 | Обоснованный immutable aggregate; важнее связи и состояния |

### SourcePin

19 полей объединяют identity документа, display metadata, fragment/locator/quote, parser/parse digest, внешние IDs и annotation проверки. Много optional полей заставляет потребителей постоянно отличать documentary/partial/complete evidence.

Полезны DocumentVersionIdentity, CompleteEvidenceReference, ParseIdentity и отдельный SourceVerification. Legacy/partial reference должен остаться явно допустимым кандидатом там, где требуется совместимость.

Конструктор не может доказать истинность цитаты. [SourcePinService](https://github.com/Volodya1000/SolutionArchitectAI/blob/45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9/backend/src/solution_architect_ai/application/internal/architecture/sources/source_pin_service.py) уже проверяет реальные метаданные, original/parse, fragment, диапазон, quote и digest перед использованием/публикацией. Обход публикационной проверки не найден.

### DiscussionView

Тип discussion определяет допустимые идентификаторы, но плоский view содержит много независимых nullable полей и повторно используется внутри DiscussionBinding. На входе CreateDiscussion уже использует правильный discriminated union subject. Его подход можно распространить на внутреннюю модель, сохранив внешний DTO.

### DesignContext

Модель, выбор requirement/view/scope, manifest_json и input_digest связаны, но представлены независимо. Текущие builders обновляют manifest и digest вместе; расхождение в рабочем пути не найдено. Компактный snapshot identity с digest, вычисляемым от canonical content, уменьшит риск будущих ошибок. Сама ширина контекста не повод дробить его на искусственные сервисы.

## 6. Что нельзя исправлять механически

- Extraction COMPLETED + error_code может быть корректным: fail_continuation сохраняет завершённое извлечение, но сообщает об ошибке позднейшего clarification continuation. Анализ может быть снова открыт. Нельзя перенести сюда общий запрет переходов из terminal из chat/run автомата.
- Следует различать extraction result, current analysis cycle и continuation outcome; это отдельная модель, требующая сохранения текущих reopen/recovery сценариев.
- Frozen контейнеры клиентов/worker-ов не обязаны делать stateful collaborators неизменяемыми: они фиксируют wiring, а не value semantics.
- Mapping-поля не всегда изменяемы на практике: несколько контекстов уже оборачивают их в MappingProxyType. frozenset тоже неизменяемый.
- ContextIdentity/ContextPayload с list собираются локально и сразу сериализуются; реальные stale digest из-за их изменения не найдены.
- Clarification planner изменяет рабочий payload и после этого перестраивает messages. Можно сделать явную фазу builder → immutable result, но нельзя объявлять нынешние сообщения устаревшими без воспроизведения.
- Архитектурная сущность с ID и жизненным циклом не становится value object только от frozen. Value objects полезны внутри сущности; для самой сущности важны переходы состояния.
- Включение validate_assignment на всех DTO не заменяет атомарные переходы нескольких полей и не защищает изменение внутренностей list/dict.
- model_validate(existing_instance) может не перепроверять уже существующий объект. Гарантию надо строить на правильной модели создания/перехода, а не на названии вызова.

## 7. Рекомендуемый порядок изменений

### Этап 1. Локальные проверки с подтверждёнными примерами

Общие positive revisions, полный identity registry, корректные coverage counts, согласование LLM/config budgets, проверка DB-bound text. Уточнить статусные словари и scale там, где контракт уже определён. Каждый дефект закрыть тестом, который воспроизводит текущий пропуск, плюс положительным контролем.

### Этап 2. Внутреннее состояние Proposal и preview

Сохранить API ProposalView. Ввести внутреннюю композицию, цельные acceptance receipt/audit и именованные переходы. Устранить model_copy(update=...) именно там, где он заменяет бизнес-переход. Выразить результат DesignPreview типами/фабриками с нужными обязательными полями.

### Этап 3. Journal, task binding и hydration

Таблица допустимых journal-комбинаций с исключениями recovery; локальные проверки на construct/read; ReadyGitBinding; parity checks scalar/JSON. Учитывать старые записи и исторические результаты, не переписывать их молча. DB CHECK добавлять вместе с миграционным анализом и нужной проверкой совместимости.

### Этап 4. Evidence и clarification state

Разделить полные/неполные evidence references, answer/assumption/resolution, сборку контекста и готовые immutable результаты. Явно различить extraction и continuation. Проверки реальных источников, прав и конкурентного состояния оставить в прикладном слое.

Не объединять эти этапы с очередным массовым переносом файлов. Существующая декомпозиция PR #70 уже помогает найти владельцев правил; следующий эффект даст укрепление контрактов состояний.

## 8. Выполненная проверка

Три скрипта в evidence/ воспроизводят результаты без записи в приложение, подключения к БД или вызовов LLM. Запускать из корня checkout указанного коммита с PYTHONPATH=backend/src. Скрипты печатают поведение текущей версии; это исследовательские пробы, а не готовые regression tests для будущего исправления.

```bash
PYTHONPATH=backend/src python evidence/invariants.py
PYTHONPATH=backend/src python evidence/invariant_probe.py
PYTHONPATH=backend/src python evidence/probe_boundary_invariants.py
```

Для invariant_probe.py нужен штатный fixture backend/tests/fixtures/backend_refactor/design.json в checkout.

Существующие unit-тесты:

```bash
PYTHONPATH=backend/src python -m pytest -q \
  backend/tests/unit/test_architecture_analysis_integrity.py \
  backend/tests/unit/test_architecture_model_v11.py \
  backend/tests/unit/test_architecture_invalidation.py \
  backend/tests/unit/test_proposal_lifecycle.py \
  backend/tests/unit/test_extraction_policy.py
```

Результат: **51 passed**. Полный интеграционный прогон не выполнялся. Прохождение этих тестов не опровергает новые находки: спорные комбинации отсутствуют в их проверяемых случаях.

Контрольные пробы также показали, что nested extra properties и попытка прочитать malformed SourcePin как упрощённый Source корректно отвергаются. Эти подозрения исключены из замечаний.

## 9. Критерии результата будущего рефакторинга

1. Ревизия, бюджет, диапазон и другие локальные значения не создаются в противоречивой форме доверенным внутренним API.
2. Ошибочные пользовательские черновики по-прежнему сохраняются и редактируются с достоверной диагностикой.
3. ACCEPTED не появляется без согласованного receipt/audit; READY не появляется без нужного результата.
4. Journal не восстанавливает completed+pending или несовместимый terminal result, сохраняя допустимые recovery-состояния.
5. Scalar SQL и JSON snapshot не выдаются как два противоречащих друг другу состояния.
6. Immutable outcomes остаются неизменяемыми и по вложенным коллекциям.
7. API, JSON wire formats, deterministic serialization, digests и исторические fixtures сохраняются либо мигрируются явно.
8. Transitions, транзакции, idempotency, cancellation, concurrency и recovery остаются согласованными; value objects дополняют эти гарантии.
9. Изменения уменьшают число мест, где потребитель обязан повторять проверки optional-полей, а не просто увеличивают количество классов.
