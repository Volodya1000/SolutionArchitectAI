# Целевая архитектура P05

[Исследование](README.md) · [Аудит кода](audit.md) · [Проверочные BRD](cases.md) ·
[Задание на реализацию](implementation.md)

Имена новых DTO/модулей ниже — предлагаемый контракт. Они пока не реализованы.
Существующие классы и ограничения приведены в аудите. Один прикладной режим
`initial_architecture` дополняет нынешний ArchitectureDesignAgent и журнал предложений.

## Маршрут архитектора

1. Создать задачу и загрузить собственный BRD штатным экраном документов.
2. Извлечь требования и открыть их источники. Частичный/failed анализ допускает
   просмотр и восстановление, но не выдаётся за готовое основание проектирования.
3. Ответить на существенные вопросы. Разрешить обязательные противоречия,
   завершить цикл; исторические цитаты и происхождение ответа сохраняются.
4. Перейти к проектированию. `AnalysisBasis` показывает редакции BRD, выбранный
   цикл, требования, решения, принятые допущения/открытые риски и ограничения охвата.
   Принять этот анализ в основу существующей командой `import-analysis`.
5. Нажать «Предложить первоначальную архитектуру». Готового каталога и named view
   не требуется. Выбор существующего обсуждения или штатное «Новое обсуждение
   проектирования» создаёт контекст истории; UUID скрыты за именами.
6. Дождаться сохранённого предложения. Изучить назначение компонентов, границы,
   данные, направления обменов, точные основания, существенную альтернативу,
   допущения и открытые контракты. Это предварительный проект, не утверждённая система.
7. При необходимости изменить названия/назначение, выбрать состав и отклонить
   допущения. «Проверить выбранный состав» создаёт новую immutable редакцию
   предложения без LLM и без записи draft. Старый вариант доступен по ссылке.
   Новые сущности или существенная смена границ идут через отдельное дочернее
   предложение с текстовым запросом, по прежнему revise-паттерну.
8. Явно нажать «Принять в черновик». Команда относится к уже просмотренному
   candidate/review digest, не содержит присланную клиентом ArchitectureModel.
9. Получить V+1 с непустыми objects, relationships и именованным логическим видом.
   Переход «Открыть модель» закрепляет version/digest. Git HEAD прежний.
10. После reload/restart открыть ту же задачу, предложение, решение и черновик
    через существующие GET. Повторная генерация для чтения не нужна.

«Импортировать готовый каталог» остаётся дополнительным раскрываемым действием.
Его нынешние формат, проверка и receipts сохраняются. Автоматический первый проект
не должен вызывать `import-catalog` под видом пользовательского подтверждения фактов.

## Границы и повторное использование

Presentation получает task-scoped ProposalService и inbound DTO. Application
владеет readiness, manifest, выбором основания, сборкой candidate и переходами.
Чистые преобразования не знают SQL/Git/LLM. Persistence расширяет существующий
ProposalStore и ArchitectureStore. Infrastructure сохраняет SDK, decoding,
timeout/retry/capacity и executor. DI связывает режим с теми же зависимостями.
[Архитектура backend](../../backend-architecture.md).

Не использовать цепочку «записать автокаталог → сгенерировать данные → записать
связи». Даже если отдельные шаги валидны, отказ генерации оставил бы частично
подготовленную архитектуру до решения человека. Все новые объекты и связи
собираются в памяти из одного сохранённого предложения.

Существующий каталог, если он уже есть в допустимой базе, используется как
контекст и может давать `existing_ref`; P05 делает только добавления и reuse,
не переписывает чужие принятые объекты. Принятый первый проект распознаётся
по серверному Decision-маркеру задачи; повторное «первое проектирование» после
его принятия возвращает понятное состояние и ссылки на модель. Последующие
изменения остаются прежними scoped-предложениями, без начала P06 здесь.

## Основание проектирования и свежесть

Добавить task-scoped запрос основания, например
`GET /api/tasks/{task_id}/proposals/first-design-basis?run_id=…&cycle=…`.
В реализации проверить расположение статического маршрута относительно `/{proposal_id}`.
Он ничего не импортирует и не генерирует. `FirstDesignBasis` содержит:

| Группа        | Необходимые данные                                                                                                               |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Analysis pin  | run ID, cycle, resume version, completed_at, immutable input digest, версия контракта                                            |
| Требования    | Все выбранные EntityRevision, original/normalized text, проверенные pins; явные gaps/contradictions и ограничения покрытия       |
| Ответы        | Question ID/revision, answer/decision ID/revision, kind/resolution, автор/время и ссылки на исходные нормы                       |
| Документы     | file/version/SHA, parser version, parse digest; выбранные и доступные актуальные редакции тех же документов                      |
| Контекст      | Действующие rules/исключения, существующие objects/relationships и подтверждённые решения базы; отсутствие каталога указано явно |
| Draft/Git pin | Текущие V/digest, effective base HEAD и observed HEAD, task/workspace scope с сервера                                            |
| Readiness     | ready/stale/blocked с конкретными причинами и ссылками на действие; server `basis_digest`                                        |

Это прикладная проекция над итоговым P04, а не второй анализ. `needs_review`
у требования не равен незавершённому циклу: текущий preflight допускает такой
документарный вход, не присваивая quality/approval. Критерий готовности должен
согласоваться с итоговым P04, не требовать выдуманного статуса «все приняты».

Для нормального первого проекта использовать последние редакции **выбранных
документов**. Новая версия того же BRD делает прежнее основание stale: показать
разницу версий и вернуть к анализу/повторному import-analysis. Новый run без
смены документов сам по себе не заменяет явно выбранный run. Другие вложения
задачи не становятся BRD автоматически; UI показывает состав основания.
Специальный режим проектирования по историческому BRD P05 не нужен.

Проверять свежесть при открытии basis, admission, завершении генерации,
подготовке исправления и непосредственно перед accept. Вызовы LLM не выполняются
под SQL/Git locks. Обычный replay принятой команды возвращает прежнюю квитанцию
после повторной проверки доступа, даже если теперь есть новая версия документа.
Это не новое применение устаревшего проекта.

**Нужна защита гонки, не только GET-проверка.** `ProposalAcceptance` уже блокирует
WorkspaceRepositoryRow и TaskRow через `lock_task`;
[SqlAlchemyDocumentStore.prepare](../../../../backend/src/solution_architect_ai/persistence/documents/document_store.py)
блокирует TaskRow, но `complete` сейчас блокирует upload operation и добавляет
версию без той же TaskRow-блокировки. В реализации P05 необходим узкий совместимый
guard для видимости новой редакции, например TaskRow перед upload row в `complete`
и чтение текущих source versions под TaskRow в accept. Для того же analysis run
использовать существующую extraction row lock, которую берут writers уточнений.
Проверить итоговые writers P04 и единый порядок блокировок; не обещать гарантии
по незаблокированному чтению latest version. Требуется race-test двух сессий:
новый источник/решение либо виден до commit и делает кандидата stale, либо
записывается после принятого снимка. Новый сервис ревизий для этого не нужен.

## Публичный контракт предложений

Сохранить `/chats/{chat_id}/proposals`, `/proposals/{id}`, status, reject,
cancel и accept. Расширить вход запуска новым типом `StartFirstDesign`,
различимым по обязательному `design_scope="initial_architecture"`.
Старый `StartProposal` и default component scope остаются действительны.
Предпочтительна композиция/union двух типов, а не превращение всех обязательных
полей старого контракта в optional.

Новый запуск содержит operation ID, expected V/digest, оба HEAD,
analysis run/cycle/resume/digest, `basis_digest`, явное подтверждение основания
и необязательное предметное пожелание. Requirement ID и view ID не передаются:
сервер получает полный набор требований и сам создаёт будущий вид.
Нельзя подставлять первое требование, нулевой UUID или фиктивный вид ради старого DTO.

`FirstDesignProposalView` использует общую identity/generation/decision оболочку,
но имеет `FirstDesignBasis` вместо одиночных requirement/view. Индекс предложения
показывает «Первоначальный проект», название и краткое основание. Старые
`ProposalView`, index и receipt декодируются без изменения исторических JSON.
`ProposalRecord.command`, `ProposalState.basis`, mapping и queries получают
типизированные варианты; общие locks, transitions и receipt таблицы сохраняются.

Добавить команду исправления выбора, например
`POST /api/tasks/{task_id}/proposals/{id}/first-design-selection`:
operation ID, expected base V/review digest, выбранные server item keys,
разрешённые правки имени/назначения и решения по допущениям с причиной.
Ответ — receipt новой дочерней карточки. Связать её с тем же basis/namespace,
сохранить команду и выбранный packet в прежнем журнале; parent становится
superseded атомарно с созданием child. Это команда существующего сервиса,
не новый storage/lifecycle. Клиент не присылает произвольные объекты, UUID,
provenance, quality, approval, source quotes или endpoints из другой задачи.

Внутри короткой транзакции selection использовать существующие claim/finish
переходы и проверку родителя, без запуска background LLM. Ручная правка назначения
имеет собственные actor/time/basis в typed команде: старые цитаты не становятся
автоматическим доказательством нового текста. Повторить проверяемые ограничения,
показать ручное происхождение и сохранить прежнее объяснение в parent.

Accept остаётся `ProposalCommand`: operation ID, expected V, review digest,
необязательная причина. Выбор не применяется внутри accept «на лету» — сначала
показать проверенное исправленное предложение, затем принять именно его digest.

## Внутренний ответ агента

Добавить отдельные `FirstDesignResponse`, prompt и manifest с собственной версией.
Не включать всю новую схему в ответы component/data/interaction: существующие
тесты специально ограничивают их размер. `ArchitectureDesignAgent` остаётся один.
Его внутренний контекст расширить вариантом `FirstDesignContext`, а не optional
requirement/view в каждом прежнем `DesignContext`. Общий индекс facts/aliases
выделять через узкий контракт по фактическим потребителям валидатора.

Два результата: `propose_initial_architecture` либо существующий по смыслу
`needs_input` с существенным вопросом, пробелом и зависимым решением.
Во втором случае нет candidate/draft; вопрос основан на текущих sources,
а пользователь возвращается к штатному уточнению. Не писать новый вопрос
в замороженный `AnalysisSnapshot` и не выдумывать ответ от имени архитектора.

| Часть предложения | Контракт и ограничение                                                                                                                                                        |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Заголовок/граница | Название и назначение проектируемой системы; что входит и что исключено; минимум одна существенная альтернатива с последствиями                                               |
| Активные объекты  | local key, kind, name, purpose/responsibility, owner reference, disposition, основания и необходимость; reuse только по разрешённому existing alias                           |
| Данные            | local key, состав/назначение, владелец, persistent storage либо transient, обязательные известные retention/readiness/classification; неизвестные поля не заполняются фактами |
| Потоки            | local key, источник/получатель, data refs, направление, access mode, известные периодичность/готовность/ограничения; evidence на каждый                                       |
| Вызовы            | Инициатор, получатель, интерфейс и известные protocol/port/security, ссылки на поток; данные ответа могут иметь обратное направление                                          |
| Решения           | Связанные requirements/rules/sources/answers, обоснование, границы, альтернатива; не только одно общее объяснение всей модели                                                 |
| Допущения         | key, текст, почему нужно, зависимые элементы, ответственный, условие проверки, риск/последствия, mitigation; начальный статус proposed                                        |
| Открытые сведения | Недостающий факт/контракт, существенность, затронутые элементы и ограничения результата; отдельно от принятых допущений                                                       |
| Покрытие          | Для каждого выбранного requirement ref: candidate subjects, либо явно открытое условие/обоснованная неприменимость; это карта рассмотрения, не confirmed coverage             |

Начальные пределы для fake-проверки: до 40 активных объектов, 40 data objects,
80 отношений, 20 решений и 12 допущений. Это верхние границы защиты размера,
**не целевой состав** и не результат performance-измерения. A/B/C должны помещаться
без добивания списков. Верхние границы и output budget подтвердить измерением
схемы/полного pack; при невозможности выдаётся понятный отказ до записи.

Disposition объекта — отдельное перечисление: `documented_existing`,
`proposed_new`, `unconfirmed_external`. Последнее обозначает открытую внешнюю
границу, не готовый корпоративный актив. «Существующий по BRD» требует точной
цитаты о существовании/возможности; reuse существующего ID требует допустимого
каталожного alias. Отсутствующий каталог не разрешает выдумывать активы.
Для неизвестной платформы можно предложить **новую** логическую БД/компонент
с явным обоснованием и допущением о размещении, не назвать её имеющейся PostgreSQL.

Source existence и authorship независимы: `Provenance.kind="ai"` может описывать
предложенную моделью запись уже существующей по BRD системы. Не переводить её
в `source_fact` только из-за совпадения подстроки. `source_fact` имеет собственный
инвариант Requirement revision + SourcePin и не является результатом внешней
проверки системы. В persisted object сохранить типизированно проверенный
атрибут `design_origin` через единый mapper; отсутствие атрибута у старого
импортированного объекта означает «не классифицирован», а не «существует».
Не использовать provenance.kind как замену disposition.

Сам по себе атрибут из произвольного импорта не подтверждает disposition:
при чтении связывать его с принятым typed packet/Decision и доступными источниками.
У manual-каталога показывать «заявлено архитектором» и его основание; не выдавать
подставленный `design_origin` за серверную проверку. Reuse ID означает повторное
использование записи модели, а факт наличия актива определяется отдельно.

Конкретный неизвестный контракт не заполнять «типовым HTTPS» или сочинённым API.
Сохранить логический кандидат обмена как data_flow с открытой связью с вызовом;
не создавать готовый Interface с выдуманными protocol/port. Так можно принять
первый логический черновик с явным пробелом C, не подтвердив реализацию интеграции.
Если неизвестность не позволяет выбрать безопасную границу решения, вернуть
needs_input. Значение существенности и последствие должны быть видны человеку.

## Сборка кандидата и стабильные ID

1. Проверить схему, уникальность keys, допустимые aliases и основания. Не принимать
   UUID от LLM как полномочие читать или изменять запись.
2. Выделить ID для всех новых элементов до разрешения ссылок:
   `uuid5(root_proposal_id, "initial-design/v1/<kind>/<local_key>")`.
   Имена и порядок не участвуют. Сохранить namespace/полный key → ID mapping
   в versioned manifest; проверить пересечения со всеми ID базы/вида.
3. В первом проходе построить систему-владельца и объекты. Во втором — данные,
   интерфейсы, отношения, их связи и вид/nodes/edges. Новые концы разрешаются
   через общий локальный индекс; неизвестные ссылки и неправильные типы — ошибка.
4. Построить per-item Provenance, Decision и requirement refs. Явно связать
   зависимые элементы с принятыми допущениями через decision refs. Существующие
   requirements, sources, analysis, объекты и их ID сохранить.
5. Применить существующие чистые операции/инвалидацию, `validate_model`, checks
   referential integrity, registered revisions read-only, canonical codec и
   `describe_candidate`/diff. Не записывать candidate как draft и не регистрировать
   новые revisions на стадии preview.
6. Сохранить response, candidate, manifest/profile/prompt/schema versions,
   dispositions, assumptions и review digest в существующую ProposalRow.
   Пустой, противоречивый или невалидный ответ даёт invalid/needs_input/failed
   согласно характеру ошибки, без частично записанной архитектуры.

Дополнительный инвариант первого результата: есть проектируемая системная граница,
хотя бы один компонент с назначением и хотя бы одна содержательная направленная
связь. Visual edge или пустая association не заменяют обмен/взаимодействие,
которое следует из BRD. Достаточность покрытия остаётся явно открытой там,
где есть пробелы; общие import/edit операции сохраняют своё прежнее право
держать диагностируемые невалидные черновики.

`data_candidate`/`interaction_candidate` напрямую требуют frozen existing endpoints,
поэтому их нельзя без изменений вызвать с локальными компонентами первого проекта.
Переиспользовать их правила, типы, merge attributes, provenance, binding и view helpers;
выделять общий helper только при фактическом совпадении ответственности. Новый
чистый `first_design_candidate` оправдан новым входным графом; второй persist-сервис нет.

При исправлении выбора сохранять ID оставшихся items из родительского mapping,
включая rename. Не пересчитывать от child ID. Для новых items при отдельной
генерации сохранять namespace/новый ключ; удалённый ключ нельзя отдать другой
сущности. Полностью независимая новая генерация может иметь другие ID: стабильность
требуется внутри истории предложения/accept/replay и после рестарта, не между
случайными независимыми решениями LLM.

Выбор компонента не должен молча удалить зависимый data/flow или владельца.
Показать связанные исключения; пользователь выбирает их явно либо получает
диагностику невалидного состава. Отказ допущения блокирует зависимые элементы
до их удаления/исправления; молчаливый обход не допускается. Нельзя принять
пустой граф или только изолированные объекты ради выполнения счётчика.

## Допущения и состояния

Существующая пара `AnalysisAnswer(kind=assumption)`/`AnalysisRisk` принадлежит
замороженному анализу. Новые проектные допущения не следует дописывать туда.
Сохранять typed `FirstDesignAssumption` и решения пользователя в packet/команде
дочернего предложения в том же ProposalStore. В модели — существующие Decisions
с текстом допущения, ответственным, условием проверки, риском/mitigation и
provenance/refs. Связь Decision с карточкой восстанавливать по сохранённому
accepted proposal и его typed mapping; не парсить текст Decision как API.
Так информация сохраняется после рестарта и остаётся читаемой в runtime JSON,
без новой таблицы рисков и без изменения AnalysisSnapshot.

Принятие такого Decision означает «согласен проектировать при этом допущении»,
не «факт доказан». Quality остаётся needs_review/insufficient_data по имеющимся
правилам; approval не становится approved, not_run checks не становятся passed.
Новые отдельные процессы закрытия проектных рисков относятся к дальнейшей работе,
не нужны для показа риска и явного выбора в P05.

Не вводить новый общий автомат состояний. Нынешний `needs_input` не может содержать
кандидат одновременно с вопросом — это проверяет `validate_generation_content`.
Если кандидат построен, но проектные допущения ещё не рассмотрены, его состояние
может быть ready для **review**, но сервер не выдаёт действие accept; отдельная
readiness projection перечисляет требуемые решения. Accept обязан повторить
эту проверку при подделанном прямом запросе. После сохранённого выбора с явным
consent появляется accept. Если основания не позволяют построить candidate,
использовать настоящий needs_input без candidate.

## Инварианты и место проверки

| Свойство                                  | Обеспечение                                                                                                                                                       |
| ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Решение связано с основанием              | Per-item citations + EntityRevision/SourcePin/answer ref либо явный assumption Decision; packet validator и воспроизведение при accept                            |
| Существующее отличимо от предложенного    | Typed disposition в packet, controlled `design_origin` mapper и текстовая маркировка в review/модели; старое значение не угадывается                              |
| Неизвестное не стало корпоративным фактом | Источник на documented_existing, неизвестная граница отдельно; человек видит смысл утверждения; fake и будущая семантическая оценка проверяют отрицательные кейсы |
| ID устойчивы                              | Серверный namespace/key mapping, сохранение ID parent/child, коллизии отвергаются; acceptance воспроизводит точную карту                                          |
| Связи валидны                             | Общий индекс, типы owner/storage/interface, направления call/flow, ViewEdge endpoints, Domain + operation validators                                              |
| Устаревший анализ не используется молча   | Readiness + pinned source/decision revisions + повторная блокирующая проверка под SQL lock перед записью                                                          |
| Нет частичного проекта                    | LLM/preview не пишет draft/registry; V+1, revisions, audit и receipt в одной SQL transaction                                                                      |
| Повтор не создаёт дубль                   | Workspace operation ID + digest actor/task/action/body, replay до проверки текущего HEAD; другая команда к принятому предложению конфликтует                      |
| Reject/cancel не меняют модель            | Только прежние proposal lifecycle и receipt; поздняя генерация не может перезаписать terminal result                                                              |
| Accept не публикует                       | Переиспользование `ProposalAcceptance`; hold_ref проверяет/удерживает ref, не двигает его; publication service не вызывается                                      |
| Нет данных чужой задачи                   | Task-scoped factory, SourcePinService, ProposalStore и registry; читать и replay только после проверки прав                                                       |
| История воспроизводима                    | Immutable base/manifest/response/candidate/profile, версии prompt/contract; доступ к старой карточке отдельно от её применимости                                  |

Проверка exact quote подтверждает её байты, не истинность смыслового утверждения.
Обещание «0 выдуманных внешних систем как фактов» требует также review A/B/C,
а не только успешного `validate_citations`.

## Последовательность

```mermaid
sequenceDiagram
    actor Architect as Архитектор
    participant UI as Существующий UI
    participant Analysis as AnalysisService / итоговый P04
    participant Proposals as ProposalService / workflow
    participant LLM as ArchitectureDesignAgent
    participant Builder as Чистый builder / validators
    participant DB as PostgreSQL
    participant Git as Git repository
    Architect->>UI: Загрузить BRD, ответить, завершить анализ
    UI->>Analysis: import-analysis по run/cycle/resume
    Analysis->>DB: Неизменный анализ в draft V
    UI->>Proposals: Прочитать и подтвердить FirstDesignBasis
    Architect->>UI: Предложить первоначальную архитектуру
    UI->>Proposals: StartFirstDesign, operation ID, V/digest/HEAD/basis
    Proposals->>DB: Сохранить running и frozen manifest
    Proposals->>LLM: Один структурированный запрос без эталонов
    LLM-->>Proposals: Packet или needs_input / typed failure
    alt Есть структурированное предложение
        Proposals->>Builder: Проверить ссылки, выделить ID, собрать candidate
        Builder-->>Proposals: Candidate, diff, diagnostics, review digest
        Proposals->>DB: Сохранить proposal result, draft V прежний
    else Нужны сведения или генерация не удалась
        Proposals->>DB: Сохранить needs_input / invalid / failed, без candidate draft
    end
    UI->>Proposals: GET proposal
    Proposals-->>UI: Состав и основания либо вопрос / ошибка
    opt Есть кандидат для рассмотрения
    opt Исправление состава
        Architect->>UI: Выбрать состав и решения по допущениям
        UI->>Proposals: Selection command с прежним review digest
        Proposals->>Builder: Новый preview, те же ID оставшихся items
        Proposals->>DB: Immutable child, draft V прежний
    end
    alt Отказ
        UI->>Proposals: Reject с причиной
        Proposals->>DB: Decision receipt, draft V прежний
    else Явное принятие
        UI->>Proposals: Accept operation ID, V, review digest
        Proposals->>Git: hold_ref для подтверждённого HEAD
        Note over Proposals,DB: Под блокировками: freshness, доступ, точный candidate
        Proposals->>DB: Одна транзакция V+1 + revisions + decision + receipt
        Proposals-->>UI: Accepted version/digest, Git HEAD прежний
    end
    end
    Note over UI,DB: После restart: GET той же карточки и draft, без LLM
```

## Backend: конкретная карта изменений

| Область            | Изменить/добавить                                                                                                                         | Переиспользовать                                                                                                |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Public inbound/API | `models/inbound/proposal_models.py`, `presentation/routers/proposals.py`, task-scoped dependencies; новые FirstDesign/selection/basis DTO | Прежние пути карточки, command/error/receipt и task factory                                                     |
| Контекст P04       | Небольшой mapper/readiness в `internal/architecture/analysis` либо `design`; narrow reader для latest versions и locked basis             | `ArchitectureAnalysisService`, `AnalysisSnapshot`, SourcePinService, read_analysis_input; итоговый контракт P04 |
| Агент              | `agents/architecture_design_agent.py`, отдельные `models/first_design_models.py`, prompt/manifest/profile                                 | StructuredOutputGenerator, ExecutionBudget, retry policy, decoder, shared capacity/executor                     |
| Candidate          | Небольшие first_design validation/builder в существующем architecture/design/review                                                       | Domain objects, operations, invalidation, codec, evidence/reference helpers, candidate_diff                     |
| Workflow           | `workflows/proposals/generation.py`, proposal_context/preview/validated_candidate; ветвление по типу basis/response                       | Admission, generation snapshot, stale handling, immutable child/recovery                                        |
| Принятие           | `proposal_acceptance.py`, `proposal_acceptance_validation.py`: новый reproducer/readiness, тот же transaction path                        | Все receipts, writer/ref locks, registry и append                                                               |
| Persistence        | `persistence/proposals/mapping.py`, store/index/claim и `ProposalRecord` поддерживают новые typed variants                                | ProposalRow/CommandRow, triggers и ArchitectureRevisionRow; не новая таблица                                    |
| Freshness race     | Узкий guard в document complete и locked analysis read после проверки writers P04                                                         | TaskRow и ExtractionRow; не второй version registry                                                             |
| DI                 | `di/providers/proposals.py`, при необходимости architecture reader composition                                                            | Существующие scopes и серверный ActorContext; не читать LLM/store из endpoint                                   |

SQL migration не предполагается: новые поля живут в versioned immutable JSON уже
имеющихся rows. Если проверка фактического trigger/mapping после P04 обнаружит
конкретную несовместимость, добавить отдельную обоснованную миграцию, не править
применённые 0016/0017. Checkpoint upgrade нужен только при изменении checkpoint
контракта; для P05 такого изменения не требуется.

## UI по прототипу #40

Сопоставление с [views.js::proposal](../../../../prototypes/desktop/views.js),
[design-review](../../../../prototypes/desktop/design-review.md) и
[coverage](../../../../prototypes/desktop/coverage.md): сохранить обзор, краткое внимание,
предметные названия, основание, сравнение, отдельные accept/publication. Прототип
имеет заранее известную отчётность; не переносить его фиксированные данные,
параметры решения и демонстрационные ответы в prompt/fake для A/B/C.

| Что должен видеть пользователь | Существующая опора и необходимая добавка                                                                                                                                                 |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Основание                      | `AnalysisBasis`, requirements `DesignEntry`, overview `NextAction`; показать полный scope/ответы/risks и stale reason; UUID только в details                                             |
| Первое действие                | `ArchitectureEntry/PreparedArchitecture`: основная кнопка генерации при пустой модели; CatalogImport раскрывается дополнительно                                                          |
| Состав и назначение            | `ProposalCard/ProposalReview` + небольшой FirstDesignComposition: имя, статус существования, owner boundary, purpose и ссылка на источник                                                |
| Данные и связи                 | Переиспользовать представление строк `model/data-tables.tsx`, `interaction-tables.tsx` через общие отображающие компоненты; источник → получатель и инициатор вызова подписаны раздельно |
| Причина и альтернатива         | `ProposalExplanation`, `ProposalClaims`, `ProposalEvidence`; добавить per-item связи и условия применимости вместо только общего текста                                                  |
| Допущения/риски                | `ProposalUncertainty` дополнить typed выбором, ответственным, условием проверки и последствиями; без общего checkbox «со всем согласен»                                                  |
| Корректировка                  | Выбор строк, доступные поля имени/назначения, список зависимостей; проверенный child review до accept; сохранить отказ/историю                                                           |
| Последствия accept             | Явно: «Будет создан черновик с … компонентами и … связями; публикация выполняется отдельно». Разница состава и полного diff доступна до команды                                          |
| Ошибка/повтор                  | `ProposalCard` status + QueryError/command mutation: schema/evidence/context-too-large/timeout/rate-limit/interrupted/stale имеют разное объяснение и следующий шаг                      |
| После принятия                 | Прежние model/overview links на V/digest, evidence/details, ID в технических сведениях; принятие не делает quality зелёным                                                               |

Не создавать новую страницу или независимый Query cache для того же proposal.
Использовать `taskKeys`, `refreshArchitecture`, `use-command-mutation`, прежние
ключи pending commands и постоянные адреса. Unknown HTTP outcome сохраняет исходное
тело/operation ID; повтор не превращается в новую генерацию. У confirmed failure
новый child требует явного повторного запуска. Повтор GET при reload — чтение.

OpenAPI экспортировать штатно, TypeScript/Zod генерировать через
`pnpm --dir frontend api:generate`, затем `api:check`. Нельзя вручную редактировать
generated или сделать обязательный JSON-редактор вместо состава. Обе темы,
390/360 px, клавиатура, длинные названия/цитаты и возвращение к выбранной строке
проверяются адресно; общий UX-редизайн P07 сюда не входит.
