# Backend: инварианты, значения и согласованные состояния

[Закрытие замечаний PR #74: переходы ProposalState, принятие, причина отклонения
и независимые инварианты](proposal-transitions.md).

Основание: [полный исходный аудит](audit-source.md), проверенный на `45ec4a8135afa76c052dd1d6a6ed4c0b4252aba9`.
Повторная проверка и рефакторинг начаты от `main@3f746ffc58e2154d3083b5e0da0ddb7f61972964`.
PR #70 уже объединён; эта база также включает PR #71 и #73. Ветка: `refactor/backend-domain-invariants`.
Перед открытием PR ветка перенесена на `main@d382ce5` с документацией и автономным прототипом;
backend product-код базы не изменился.
В копии исходного отчёта оформлены inline code и три ссылки для Markdown lint;
содержательные правки не внесены. Хеши приложения, копии и контрактов: [contracts.json](contracts.json).

## Объём повторного исследования

AST-инвентаризация охватывает весь `backend/src/solution_architect_ai`, включая миграции и инициализаторы:
548 Python-файлов, 45 800 строк и 776 классов на исходной main; 167 dataclasses, 158 frozen, 277 Pydantic-классов и наследников.
Точные текущие числа и определения: [scope.json](scope.json), [исходная инвентаризация](before-model-inventory.csv), [итоговая инвентаризация](model-inventory.csv).
Количество объявлений не используется как оценка качества. CSV содержит также обычные классы, Protocol, enum, изменяемые контейнеры и число атрибутов экземпляра.

Помимо перечисленных в аудите моделей просмотрены Domain, DTO команд и результатов, входы LLM, контексты и budgets,
extraction/clarification/review/reopen, draft/proposal/publication/task lifecycle, codec/canonicalization,
read/write mappings, SQL-проекции, миграционные ограничения, DI/config, source verification, checkpoint и recovery.
Чистые вычисления остаются в Domain/Application; SQL и проверки актуального внешнего состояния остаются в Shell.
Frontend, промпты, CI-конфигурация и dependency lock не изменяются.

## Полный чек-лист исходного аудита

| Пункт | Актуальность на базе | Результат |
| --- | --- | --- |
| A1: revision объектов, связей, решений | Подтверждено | Общая проверка `PositiveRevision` для всех пяти ревизируемых каталогов. Ошибочный кандидат восстанавливается с `invalid_revision`, остаётся редактируемым. Проверенный снимок его не допускает. |
| A2: UUID visual/runtime | Подтверждено | Runtime-проверка включает node, edge, reference и group вместе с исходными каталогами. Область уникальности не расширена на UUID владельцев и ссылок. |
| A3: coverage, status, renderer scale | Подтверждено | `FragmentCoverage`: целые неотрицательные счётчики, processed не больше total, complete требует равенства. Проверяются словарь requirement status и положительный конечный renderer scale. |
| A4: LLM/config budget | Частично исправлено PR #73 | Main уже учитывает input_limit/shared_context и остаток входного окна. Оставалось расхождение output/service reserve. Config и ContextPolicy теперь используют один `TokenBudget`; независимые входной и выходной лимиты сохранены. |
| A5: PostgreSQL TEXT / NUL | Подтверждено | Общая проверка U+0000 для DB-bound `Text` и `ChatTitle`. Ничего не удаляется молча. Raw JSON черновика и JSON-снимки сохраняют прежний формат. |
| B1: ProposalView, receipt, audit, copying | Подтверждено | Внутренний `ProposalState`: identity, basis, generation/explanation/changes, decision/receipt. Карточка остаётся плоской. ACCEPTED требует полного аудита, точного digest и следующей версии базы; готовность и переходы проверяются. |
| B2: completed + pending journal | Подтверждено | Конструктор, JSON hydrate и сохранение проверяют terminal/result/error, recipe identity и монотонность progress. Именованные freeze/prepare/publish/succeed/reject. Все три command kinds сохраняют свои допустимые результаты. |
| B3: TaskBinding READY без Git | Подтверждено | READY гарантирует полные Git-поля; `ReadyGitBinding`, проверка SHA и принадлежности ветки задаче. Обычный replace и JSON hydrate перепроверяют значения. Некорректная SQL binding возвращает StoredDataCorrupt. |
| B4: answer/assumption/resolution | Подтверждено | AnswerContent/AssumptionContent, ResolutionAudit/ResolvedAssumption, атомарное разрешение, согласованное преобразование связанного риска. DecisionResult и вложенные значения immutable. Полностью отсутствующий исторический audit представлен явно как LegacyResolution. |
| B5: READY preview без результата | Подтверждено | Конструктор требует candidate, digest, review и изменения. READY содержит проверенный immutable graph. INVALID может сохранять плохой кандидат и diff; ALREADY_ACCOUNTED по-прежнему может обходиться без review digest. |
| B6: frozen + mutable list | Подтверждено | Завершённые DesignRecord используют tuple, включая вложенные evidence/operations/claims. JSON остаётся массивами; strict parsing, native schemas и текст цитат сохранены. |
| B7: SQL / JSON | Подтверждено | Proposal identity/state/command сверяются при hydrate; write не меняет identity. Journal сверяет все дублируемые скаляры и наличие/отсутствие frozen columns в обе стороны. Общий extraction reader проверяет id, operation id и status. |

Исторический словарь requirements проверен по fixtures и evidence: `needs_review`, `accepted`, `Задано входными требованиями`.
Документарный статус оставлен буквально, без нормализации JSON или digest. Придуманные статусы получают диагностику.
`complete=false` при равных счётчиках допустим: семантическая проверка или предупреждения могут ещё оставаться.

## Дополнительно обнаруженные проблемы

1. `DiscussionView` допускал любой kind без обязательных идентификаторов. Теперь он проверяет и возвращает существующий discriminated union subject; `model_context` использует этот subject. Вложенный DiagramSource также immutable.
2. `DesignContext` можно было скопировать с digest от другого manifest. `ContextSnapshotIdentity` вычисляет digest; конструктор проверяет соответствие и scope выбранного subject. Текущие builders сохраняют прежние canonical bytes.
3. В импортированном analysis терялись положительная revision/status вопроса и неотрицательные cycle/resume_version; risk status также проверяется по существующему словарю.
4. `model_construct` и устаревший `copy(update=...)` обходили гарантии даже после frozen. Для завершённых ImmutableDTO эти API тоже валидируют. Прямой `model_copy`, deep copy и повторная validation не создают непроверенную мутацию.
5. Успешная инициализация могла содержать INITIALIZING вместо исходного READY binding. Проверяются и результат, и его исходный HEAD. Успех base acceptance также связывается с task/version/base.
6. Audit reason мог исчезать при преобразовании карточки без authorship. Такой объект отклоняется. Receipt не может относиться к другой версии основания.
7. `ValidationView` допускал противоречие между flag и issues. Теперь они проверяются вместе. При этом диагностика DraftView остаётся закреплённой за сохранённой ревизией; свежий codec/ValidatedArchitectureModel проверяет текущую корректность отдельно.
8. Внутренние frozen ProposalState/DesignContext могли сохранять переданный Python list вопреки tuple-аннотации. На границе готового значения проверяется фактическая вложенная неизменяемость; два regression-теста сначала воспроизвели обход.
9. SQL timestamp journal не сравнивался с intent. Добавлены проверка created_at и 17 независимых вариантов повреждения SQL-проекций; до исправления только изменённый timestamp проходил чтение.
10. Proposal writer принимал новый локально согласованный snapshot без проверки его связи с предыдущим. Теперь под прежними блокировками проверяется преемник: identity/basis неизменны, terminal generation/receipt не переписываются, нет возврата к running и человеческого решения до READY. Девять отрицательных случаев отклоняются, обновление UI actions сохраняется.

Подозрение о NUL в ProposalText исключено: proposal хранит его в JSON, а текст служебного SQL-сообщения постоянный.
Проверка DB-bound текста не распространена на произвольные JSON-поля.
Предложение обновлять историческую диагностику при каждом чтении также отклонено: существующий контракт
`test_validation_is_pinned_to_saved_revision` требует сохранить результат прежней проверки.
Historical valid-маркер DTO не является сертификатом текущего checked graph; это проверяется отдельным тестом.

## Где проходят границы гарантий

| Граница | Разрешённые значения | Гарантия |
| --- | --- | --- |
| Raw input / ArchitectureModel | Повреждённые JSON-байты, структурные ошибки, устаревшие ссылки и неполные documentary pins | Исходный ввод и диагностика сохраняются. Конструктор кандидата не требует корректного графа. |
| Локальные значения | Revision, fragment coverage, source range, token budget, document/parse/evidence identity, receipt/audit | Проверяются при создании и replace; без I/O. |
| ValidatedArchitectureModel | Целый структурно корректный граф без mutable значений | Сам пересчитывает validation; переданный valid-маркер не является сертификатом. |
| Завершённый lifecycle/result | ProposalState, READY preview, DecisionResult, journal operation, READY binding | Зависимые поля проверяются целиком. Завершённые вложенные значения нельзя менять отдельно. |
| Прикладной сценарий | Доступ, существующие источники, совпадение цитаты с parse, актуальный Git HEAD, CAS, registry, reviewed candidate | Проверяется сервером с I/O и прежними блокировками/транзакциями. Ни один маленький VO не объявляет эти факты доказанными. |

`PositiveRevision` не подставлен механически вместо int во всех raw dataclasses.
Это сохранило восстановление и исправление ошибочных ссылок через команды. Сильная гарантия относится к checked boundary;
перечень ошибок кандидата остаётся результатом чистого валидатора.
`SourcePin.complete_evidence()` отделяет полную ссылку от допустимого partial/legacy кандидата;
`DocumentVersionIdentity`, `ParseIdentity`, `CompleteEvidenceReference` не доказывают истинность цитаты.
SourcePinService продолжает проверять реальные original bytes, metadata, parser, fragment, locator, quote и digest.

ImmutableDTO применяется к завершённым значениям, а не ко всем DTO. Extraction/clarification planning и рабочие SourceRef
сохраняют осмысленную изменяемую фазу сборки. Stateful clients/workers внутри frozen wiring containers не превращены в value objects.
Проверка immutable graph не копирует произвольные collaborators и не вводит глобальное замораживание приложения.
Низкоуровневое изменение `__dict__`/`object.__setattr__` не является поддерживаемым API модели.
Создание другого локально корректного значения через dataclasses.replace не доказывает допустимость перехода сущности.
ProposalState и ArchitectureOperation проверяют преемника при сохранении; поэтому копирование не обходит историю и receipt.

## Структура ключевых моделей

| Модель | До | После и причина |
| --- | --- | --- |
| ProposalView / ProposalRecord | 45 полей карточки были внутренним состоянием | Во внутренней записи ProposalState из 8 смысловых компонентов; explanation/changes и audit/receipt разделены. Внешние 45 полей и старый ключ `view` при сериализации записи сохранены явным mapper. |
| ArchitectureOperation | 10 независимых полей | Тот же journal envelope; terminal contract, результат конкретной команды, recipe и контролируемые переходы. Не добавлены 12 классов состояний. |
| TaskBinding | 8 полей, optional Git | Тот же wire record; READY даёт проверяемый ReadyGitBinding. Транзитные состояния и reconciliation сохранены. |
| DesignPreview | 10 полей, READY с пустым результатом | Тот же wire envelope с проверяемой готовностью; checked graph отделён от INVALID candidate. |
| DecisionResult / AnalysisAnswer | По 21 плоскому полю | Совместимые поля на границе; content и resolution представлены проверяемыми вариантами. Raw AnalysisAnswer остаётся импортируемым кандидатом, immutable DecisionResult проверяет содержимое по той же доменной политике. |
| SourcePin | 19 полей смешивали full/partial evidence | Формат сохранён; внутренняя полная ссылка композирует document identity, fragment/range/quote и parse identity. Verification остаётся отдельным результатом I/O. |
| DiscussionView | 16 полей, kind без subject | Плоский API сохранён; проверяемый типизированный subject и immutable вложенный source. |
| DesignContext | 13 полей и независимые manifest/digest | Агрегат оставлен; snapshot identity вычисляет digest, конструктор проверяет пару. Selection/model/manifest строятся существующими builders и воспроизводятся при acceptance. |
| AnalysisQuestion / ClarificationQuestion | 17 полей, текущая и предыдущая база | Смысл prior fingerprints/history сохранён; локальные гарантии замороженного вопроса проверяются. Рабочий planner не дробится только ради числа полей. |
| CheckResult | 17 полей | Формат и existing freshness/input/validator проверки оставлены; выдуманный новый lifecycle не введён. |
| ArchitectureModel / AnalysisSnapshot | 16 / 13 полей коллекций | Обоснованные агрегаты сохранены. Для ArchitectureModel добавлена checked boundary; в analysis усилены локальные гарантии и сохранены history/reopen связи. |
| ModelDocument | 18 полей формата | Не раздроблен: это serializer contract. Формат 1.1 и deterministic serialization сохранены. |

## Journal и допустимые исключения

- PREPARED/GIT_PREPARED/GIT_PUBLISHED имеют pending outcome и не содержат terminal result/error.
- COMPLETED требует succeeded, conflict либо rejected. Succeeded имеет результат своей команды и ready inputs; failed outcome имеет error без результата.
- Publish связывает operation/task/version и результат с замороженным recipe; recipe не меняется после freeze.
- CREATE_TASK_BRANCH успешно завершается без FrozenCommit и возвращает исходный READY binding.
- Ранний HEAD conflict может завершиться до выбора draft revision и без recipe.
- Успешный результат может одновременно требовать reconciliation после внешнего advance; оригинальный receipt остаётся неизменным.
- Повторное сохранение не меняет intent, recipe или terminal outcome и не откатывает progress. Проверка выполняется под уже существующей SQL row lock.

Проверка journal/TaskBinding локальна. Наличие объекта Git, retention/staging proof и фактический HEAD
по-прежнему определяются Git adapter и восстановлением; они не выводятся из одного статуса объекта.

## Совместимость persistence

SQL-проекции identity/status сравниваются с JSON, а не выдаются как разные состояния. Ошибки JSON и противоречия
переходят в существующие StoredDataCorrupt/StoredExtractionCorrupt. Операции чтения не переписывают архивы и не исправляют их молча.
Диагностика сохранённой draft revision также не переписывается при добавлении правил.
`DecodedModel.validated` и `ValidatedArchitectureModel` обеспечивают свежую проверку для проверенного результата.

У extraction `version_ids`, `analysis_scope` и usage counters исторически являются read projections:
команда владеет выбором источников/scope, SQL владеет бюджетом. Старые snapshots реально содержали response defaults `[]`/`""`.
Они читаются по прежнему правилу; эти defaults не объявлены повреждением. Identity, operation id и lifecycle status сравниваются строго.
Ошибка clarification continuation не запрещает COMPLETED extraction. Повторное открытие анализа, retry и recovery остаются отдельными сценариями.

Схема БД и миграции не меняются. Усилены именно constructors/hydration/writers существующего формата,
без backfill или переписывания immutable revisions. Добавление CHECK по всей структуре JSON потребовало бы версии snapshot
и отдельной проверки production-архивов; оно не заменило бы typed validation, источники, CAS и проверки реального состояния.
Повреждённая ранее запись теперь обнаруживается; поддерживаемые исторические формы читаются явно.

LegacyResolution допускает полностью отсутствующие исторические поля разрешения, включая reason, и сохраняет их буквально.
Частично заполненный audit отклоняется. Новый `resolve` принимает целостный ResolutionAudit, повышает revision один раз
и создаёт связанный immutable RiskView. Legacy-данные не получают выдуманного автора/времени.

## Воспроизведения и тестовая стратегия

[Воспроизведения до исправления](reproductions.md) связывают каждый дефект с конкретным regression test.
Сначала получены красные проверки исходного поведения, затем исправления; дополнительные guards проверены обратимыми целевыми мутациями.
Контрольные положительные сценарии включают empty/partial coverage, границы token reserve,
legacy/partial pins, invalid draft, INVALID preview с diff, ALREADY_ACCOUNTED без нового review,
ранний conflict, initialization без recipe и succeeded с reconciliation.

Property-based testing рассмотрено. Наборы состояний и критические границы малы и явно перечисляются параметризацией;
для них добавлены детерминированные boundary/transition combinations без новой зависимости и недетерминированного CI.
Не меняются coverage thresholds, архитектурные allowlists, assertions бизнес-сценариев или лимиты сложности.
Фикстуры с READY без Git, ACCEPTED без receipt/audit и мутациями frozen responses переведены на согласованные значения;
тесты гонок, source verification, rejected/stale, reopening и recovery продолжают проверять прежние результаты.

## Проверки

Точные команды и итоговые результаты записываются в [verification.md](verification.md).
Исходная main: **1498 unit/adapters/quality passed, 1 Windows skip; 660 integration passed**.
Финальные локальные результаты: 1662 unit/adapters/quality passed, 1 Windows skip; 660 integration passed.
После защиты proposal writer отдельно прошли 113 integration cases; последние boundary additions также прошли.
Совокупное локальное покрытие: 94.22% против 93.94% на базе; строки и ветвления также выросли.
Полный CI на окончательном head, включая 1676 unit cases: [checks PR #74](https://github.com/Volodya1000/SolutionArchitectAI/pull/74/checks).

Сравнения OpenAPI и четырёх native LLM schemas побайтовые.
Существующий `test_backend_refactor_compatibility.py` сравнивает storage JSON, manifest, context, preview,
карточки и input/review/applicability digest для трёх scopes с независимыми историческими fixtures.
Новые проверки подтверждают round-trip старого плоского ProposalRecord и JSON arrays после tuple.
Не меняются HTTP endpoints, SSE vocabulary, prompt text, manifest versions, digest recipes, lock order,
transaction boundaries, Git CAS, source reservation, task/workspace authorization и shared LLM capacity.

## Известное ограничение исторического checkpoint harness

Документированный historical SHA `c764ecf44bcffdb587b85058ab0587c2c09ab941` проверен настоящими отдельными процессами и PostgreSQL.
После обновления переводов DI imports harness дошёл до continuation. Сценарий A останавливается с `model_profile_changed`;
то же воспроизведено на **неизменённом product-коде main@3f746ff**. Это существующая защита после изменений профилей/промптов PR #73,
а не регрессия этих моделей. B–E в этом старом harness после остановки A не объявляются пройденными.

Начальное чтение сохранило SQL snapshot JSON и checkpoint channels. Наблюдённые отличия read projection:
configuration_current/current_pipeline_versions и четыре добавленных optional-поля profile.
Harness теперь нормализует только DTO defaults и вычисляемые метаданные текущего pipeline;
raw SQL JSON, все checkpoint values, parts, revisions, operation identity и business data сравниваются точно.
Архив [checkpoint-comparison.json](checkpoint-comparison.json) фиксирует оба запуска и причину остановки.
Повторы на чистых commits `9c4859d` и `232471b22a5703142a15af11cf009d478d1685f2` получили тот же отказ.
Проверка профиля не отключается; старый partial extraction не продолжается молча с другой семантикой LLM.

Это ограничение не закрывается добавлением фиктивной миграции или ослаблением harness.
Полный integration CI и process-crash/recovery проверки текущего baseline остаются обязательными.

## Оставленные осознанные границы

- Raw candidates и рабочие planner DTO не объявлены checked results; невозможно одновременно запретить все их ошибки и сохранить редактор некорректных черновиков.
- Не добавлены VO для каждого UUID/string и универсальная state machine. Форматные envelopes не дробятся без отдельного предметного смысла.
- Неизвестные source truth, права, current HEAD и актуальность registry требуют I/O и остаются сценарными проверками.
- CheckResult и prior question fingerprints не разделены механически; их текущие агрегатные связи и сериализация сохранены.
- Исторический отказ model_profile_changed существует до этой ветки; изменение политики продолжения старых LLM-запросов требует отдельного согласованного изменения семантики.
