# Задание для отдельного Codex-чата: реализация P05

Ниже готовый самостоятельный запрос. Это план будущего функционального PR;
в документационном исследовании он не выполнялся.

> Работай в [Volodya1000/SolutionArchitectAI](https://github.com/Volodya1000/SolutionArchitectAI).
> Реализуй только P05 «Первый проект по принятому анализу» в отдельном PR,
> без merge. Дай архитектору получить первый наполненный черновик по своему BRD
> без создания JSON, поиска UUID, подготовки каталога и ручной правки БД.
> Импорт готового каталога сохрани как дополнительную возможность.
>
> Прочитай AGENTS.md, docs/technical/pilot/05-first-design.md, cases.md,
> acceptance.md, release.md, docs/technical/design-entry.md, действующий roadmap,
> backend-architecture.md, frontend.md и все документы исследования
> docs/technical/research/p05-first-design/.
>
> Перед изменениями проверь актуальный main и итоговый статус/контракт P04
> (исследование читало Draft PR #82 на 32c969d, не фиксировало его окончательным).
> Не дублируй и не переписывай открытую реализацию P04. Если она ещё не принята,
> не объявляй путь реальных A/B/C пройденным: техническую часть проверяй
> независимыми завершёнными fixtures; зависимость вынеси явно. После поставки
> P04 согласуй readiness и mapping с её итоговыми DTO/гарантиями.
>
> Используй один ArchitectureDesignAgent с отдельным scoped response первого
> проекта. Переиспользуй ProposalService/ProposalGenerationWorkflow/ProposalState,
> ProposalStore, preview/codec/Domain, ProposalAcceptance, источник/pins и прежние
> receipts/recovery. Не вводи отдельную архитектурную БД, workflow engine,
> каталог как обязательный сервис или несколько агентов без измеренной причины.
>
> Принимай только явно подтверждённый анализ. Покажи требования, ответы,
> документы/редакции, ограничения, существующий контекст и свежесть основания.
> Failed/частичный run и неразрешённый mandatory conflict проектированию не годятся.
> Новая редакция выбранного BRD требует обновления основы. Во время генерации
> не удерживай транзакцию/locks; перед accept повтори проверки в защищённой
> транзакционной границе, включая гонку новой версии документа/ответа.
>
> Новый typed packet должен предлагать system owner, компоненты/их назначение,
> данные и кандидаты потоков/вызовов, per-item основания, важное ограничение,
> содержательную альтернативу с последствиями, допущения и открытые контракты.
> Существующее, предлагаемое и неизвестная внешняя граница различимы. Неизвестная
> корпоративная система не может стать фактом, а неизвестный интерфейс —
> выдуманным HTTPS API. Не выбирай значения из противоречивых источников сам.
>
> Сервер выделяет стабильные ID по namespace/keys, проверяет каждый alias,
> owner/storage/endpoints/data/interface/call-flow link и целостность графа/вида.
> Весь candidate строится в памяти, без предварительной регистрации объектов
> и записи draft. До принятия разреши выбрать состав и исправить имена/назначение
> с аудитом; сохраняй новый immutable child preview и ID оставшихся элементов.
> Отказ допущения блокирует зависимый состав до явного исправления/исключения.
> Принимай только уже просмотренный exact candidate/review digest.
>
> Используй нынешнюю страницу «Предложения» и карточки review/evidence/diff/actions,
> overview/ModelView и паттерны pending-command. Убери обязательный каталог из
> основного пустого сценария. UUID, JSON paths и digest остаются в технических
> сведениях. Выбор и сравнение должны быть понятны по предметным именам.
> Не создавай новую design system или графический редактор. Прототип #40 —
> reference взаимодействия, не набор требований или готовая архитектура для prompt.
>
> Accept создаёт ровно одну новую непустую редакцию с компонентами и связями,
> audit и receipt одной SQL-транзакцией. Reject/ошибка/отмена не меняют модель.
> Повтор того же ID/тела возвращает исходный результат; изменённое тело конфликтует.
> Принятие не публикует, не согласует архитектуру и не выполняет merge.
> Reload/restart читает тот же результат без нового вызова LLM.
>
> Не начинай P06–P10, новый экспорт, формальные архитектурные проверки, независимый
> review-agent, Git approval/merge или диалоговое редактирование обеих схем.
> Не ослабляй CI, budgets, evidence validation и обязательные исторические контракты.
> OpenAPI/TypeScript/Zod обновляй генерацией. Backend — uv, frontend — pnpm 12.21.0.
>
> Квоту настоящей Gemini без отдельного разрешения не расходуй. Не вызывай даже
> health/probe модели в фоне. Используй fake LLM, контролируемые fixtures и
> сохранённые результаты. Эталон/разметка/контрольные ответы A/B/C не входят
> в prompt. Будущая семантическая приёмка — отдельный явно разрешённый прогон.

## Порядок выполнения в одном функциональном PR

| Шаг                       | Наблюдаемый результат                                                                   | Условие перехода                                                                        |
| ------------------------- | --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| 1. Основание              | Из завершённого P04 виден exact basis; пустая задача допускает запуск без вида/каталога | Согласованы фактические readiness/answers/source revisions; stale блокируется           |
| 2. Packet и candidate     | Fake возвращает scoped пакет; сервер строит целый graph/diff без записи модели          | Проверены пустой/невалидный/противоречивый ответ, ссылки и бюджет; old scopes unchanged |
| 3. История предложения    | Новый режим сохранён в прежнем store, читается после restart, виден в index/chat        | Старые command/view/response/receipt JSON и fixtures читаются прежним образом           |
| 4. Выбор                  | Архитектор меняет состав/имя, рассматривает допущения, видит новый child review         | Нет тихих каскадных изменений, ID оставшихся items прежние; base draft прежний          |
| 5. Принятие               | Exact preview становится одной V+1; HEAD прежний                                        | PostgreSQL race/rollback/replay, source access и stale-проверки пройдены                |
| 6. UI и сквозной контроль | Путь от своего файла до модели без импорта и возвращение после restart                  | История, предметные основания, оба режима входа, клавиатура/темы/мобильный экран        |

Не реализовывать все шаги отдельными параллельными архитектурами. Порядок позволяет
раньше проверить самое рискованное: входной контракт P04 и graph builder.

## План проверки

Ниже **план новых/расширенных тестов**, не утверждение, что они уже существуют.
Деловые комбинации держать на самом дешёвом надёжном уровне; БД/Git требуются
только там, где проверяется их настоящая транзакционность и durable результат.

| Уровень                                | Что проверять                                                                                                                                                                                                                | Опора в существующих тестах                                                                                                                    |
| -------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| Unit: basis/context                    | Все requirements и существенные answers/risks/ограничения вошли; effective answer отличим от historical quote; config/profile не меняются; pack deterministic                                                                | `design/test_context.py`, `test_architecture_analysis_integrity.py`, `test_proposal_preflight.py`, `test_data_flows.py`                           |
| Unit: packet/builder                   | Неизвестное поле/tag, empty graph, повтор key/ID, неверный owner/type, dangling ref, противоречивое направление, unknown data/interface, flow-call mismatch, collision, неверный scope                                       | `test_design_agent.py`, `test_design_reference_resolver.py`, `test_data_flows.py`, `test_interactions.py`, `test_architecture_model_v11.py`    |
| Unit: источник/происхождение           | existing claim без evidence не принят; quote от другого alias/версии не подходит; bare UUID не alias; unknown asset остаётся неизвестным                                                                                     | `design/test_evidence.py`, `test_architecture_source_checks.py`, `test_proposal_preflight.py`                                                      |
| Unit: выбор/допущения                  | Rename не меняет ID; исключение owner/endpoints диагностируется; все retained items имеют прежний mapping; consent/отказ допущения не создаёт факт; empty selection недопустим                                               | `test_proposal_acceptance.py`, `test_proposal_lifecycle.py`, `test_proposal_transition_policy.py`                                              |
| Unit: исполнение                       | 1 нормальный вызов, bounded correction/network retries; context-too-large — 0; late answer после cancel не записан; неизвестный HTTP outcome не новый run                                                                    | `test_design_agent.py`, `test_proposal_generation_snapshot.py`, `test_proposal_execution.py`                                                   |
| Adapter                                | json_text/native транспорт/decoder, duplicate keys, truncation/empty content/wrong tag, 429/503/timeout; schema и untrusted source сохраняют роли; annotations не переданы                                                   | `tests/adapters/test_structured_adapter.py`, `test_proposal_executor.py`, `test_design_evaluation.py`                                          |
| Integration PostgreSQL/Git/FileStorage | Полный start/get/select/reject/accept; новая сессия подтверждает ID/count/digest, rollback receipt→нет V+1/revisions, один победитель accept/reject, same ID replay после новой V/HEAD, changed body/actor конфликтует       | `test_design_entry_api.py`, `test_proposal_acceptance_transactions.py`, `test_proposals_store.py`                                              |
| Integration: свежесть/изоляция         | Изменились run cycle/resume/decision/source version/parse/registry/draft/HEAD; проверка во время генерации и непосредственно при accept; foreign task в том же workspace, readonly actor, недоступный источник при replay    | `test_architecture_analysis_snapshot.py`, `test_architecture_source_pins.py`, `test_architecture_scope.py`, `test_proposal_preflight.py`       |
| Integration: upgrade                   | Чтение прежних component/data/interaction proposals, pending/terminal receipts, immutable trigger не допускает подмены packet; round-trip runtime 1.1 и старого 1.0                                                          | `test_proposal_acceptance_transactions.py::test_upgrade_keeps_6a_review_and_accepts_it_with_decision_audit`, `test_architecture_migrations.py` |
| Frontend component                     | Видимый basis/статусы существования/связи/альтернатива/допущения, выбор child, stale/errors/retry, disabled accept, exact command recovery; никаких внутренних ID для обычного действия                                      | `proposals.test.tsx`, `review/proposal-fidelity.test.tsx`, `proposal-decision-audit.test.tsx`, `hooks/use-proposal-command.test.tsx`           |
| E2E                                    | Расширить `frontend/e2e/design-entry.spec.ts` отдельным no-import сценарием от upload/analysis, reject unchanged, selection child, accept/replay, открытие модели и restart readback; сохранить существующий import-сценарий | Реальный собранный app + PostgreSQL/Git/FileStorage + HTTP fake LLM, без подмены backend маршрутов                                             |

Детерминированные negative fixtures должны включать B с ошибочной записью броней
в справочник, C с выдуманным failure API, A с потерянным ограничением/proxy,
необоснованный новый корпоративный актив. Проверять реакцию boundary и видимый
пробел, не поиск слов в production prompt. Смысловые кейсы с формально корректной,
но неправильной цитатой оставить для раздельной семантической оценки; не заявлять,
что server substring check доказывает их правильность.

Для E2E полного перезапуска runtime сохранить before/after API snapshots,
object/relationship IDs, version/digest, proposal receipts и refs. Обычный reload
страницы не доказывает restart backend. Тест ошибки/отмены не должен содержать
готовую успешную архитектуру как скрытый запасной результат.

## Критерии приёмки P05 и доказательства

| Критерий карточки P05 / K6                                | Ожидаемое доказательство                                                                                                         |
| --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Действие доступно по завершённому анализу без каталога    | Пустая задача → собственный BRD → принятый basis; без JSON uploads, ручных seed/DB writes и выбора UUID                          |
| Видны требования, ответы, контекст, обновление stale      | Basis UI + source navigation одной версии; negative stale test и обновление через штатный анализ                                 |
| Компоненты/назначение/данные/связи и выбор                | Предметный состав/diff до accept; минимум одно содержательное альтернативное решение с последствиями; выбранный child фиксирован |
| Существующее/предложенное/неизвестное различимы           | В A существующие активы связаны с цитатами; B не пишет брони в справочник; C не получает придуманный failure contract            |
| Нет обязательного корпоративного каталога                 | B/C проектируются с явными допущениями/пробелами, существенная неизвестность уточняется; refusal assumption влияет на состав     |
| Отказ не меняет модель                                    | API canonical model/version/digest + Git refs до/после reject совпадают                                                          |
| После accept непустой черновик с устойчивыми ID и связями | Новая сессия читает ровно V+1, objects/relationships/view endpoints валидны; repeat и параллельный accept не создают V+2         |
| Принятие не publication/merge                             | HEAD/ref-set до/после accept прежние; publication остаётся отдельным действием                                                   |
| Битый ответ не оставляет части проекта                    | Empty/invalid/contradictory/foreign ID/duplicate ответа: нет новых draft/revisions, понятное error/retry                         |
| После перезапуска продолжение                             | Backend restart + повторное чтение задачи, карточки и V/digest/ID без LLM-запросов                                               |

На техническом этапе fake подтверждает маршрут, не выполнение реальной моделью
K6. Для будущего реального разрешённого испытания заморозить критерии A/B/C до
запуска, передавать только свои BRD и фактически сохранённые ответы на вопросы.
На A/B показать разные составы и основания, на C — отдельное происхождение
решения 24/48 и открытого/решённого failure gap. При всех прогонах фиксировать
профиль/промпт/schema/pack/SHA, все неудачные попытки, calls/usage/time.
Не смешивать лучшие части разных runs. A2/полный маршрут до архива относятся
к сквозной поставке, не расширяют реализацию P05 до P10.

Пары «до» (каталог как барьер) / «после» (no-import состав), ошибка/отказ и результат
после restart нужны на реальном UI. Desktop 1440×900, 390×844/360 px, Light/Dark/System,
клавиатура, длинные русские имена и цитаты; вывод не обрезан, локальная прокрутка
таблиц допустима. Ручное мнение архитектора не подменять automated screenshot.

## Проверки и остановка

Запускать адресные unit/adapter, затем только нужные PostgreSQL/Git integration
и E2E. Изменение общих wire-contract требует `api:generate`, `api:check`, backend-static,
frontend-static и build по правилам репозитория. Не повторять весь CI после каждой
правки. Обязательный GitHub `verify` проверять на итоговом HEAD; не ослаблять gates.
Checkpoint upgrade — только если действительно менялся checkpoint contract.

Сдать один функциональный PR с UX-путём, контрактами/совместимостью, выполненными
проверками и явно открытой семантикой, если реальный прогон не разрешён/не выполнен.
Отметки roadmap/приёмки менять только по фактическим полномочиям и подтверждённым
результатам будущего задания. В этом исследовательском PR они не меняются.
Без merge и без перехода к P06–P10.
