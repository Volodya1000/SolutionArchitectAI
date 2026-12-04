# PR #34: конкурентное review и последовательная публикация

Проверенный исходный HEAD: `949480cf672122b22dbba99ace36ee4558373a9c`.
Это узкий follow-up двух замечаний независимого review и воспроизведённого
отказа публикации A+B. Точный delivery SHA и CI указаны в
[PR #34](https://github.com/Volodya1000/SolutionArchitectAI/pull/34).
Состав проверенного исполняемого дерева зафиксирован хэшами в
[manifest](review-concurrency-publication-2026-12-03/verification.json),
исходные red/green логи — в
[checks.zip](review-concurrency-publication-2026-12-03/checks.zip).

## Воспроизведение и результат

| Проверка | До изменения | После изменения |
| --- | --- | --- |
| B сохраняет review без candidate; A отправляет прежнюю форму | HTTP 200, чужой review перезаписан | HTTP 409 `proposal_review_conflict`, без изменений SQL/Git |
| Одинаковые решения и A→B→A, всё ещё `needs_input` | Устаревшая форма принималась | Каждое новое сохранение имеет новую идентичность; старая форма получает 409 |
| Два одновременных review одного baseline | Неполный токен не различал сохранения без candidate | Ровно один 200 и один 409; проигравшая команда не записана |
| Refetch во время локального редактирования | Старые choices/confirmation соединялись с новым токеном | Новые saved choices и аудит показываются вместе; подтверждение снято; нужна новая явная отправка |
| A принято и опубликовано; затем независимо принято B | Публикация A+B: 409 `applicability_review_stale` | HTTP 200; оба решения и обе проверки опубликованы; исходный аудит A полностью сохранён |
| Изменено материальное основание A, подменён или удалён его аудит | Публикация запрещена | Публикация запрещена без новой операции, изменения черновика или Git HEAD |
| B явно ссылается на принятое решение A | Независимость не доказана | Публикация A+B запрещена |

Red запускается на исходном продукте с новыми тестами: три backend-отказа,
два UI-отказа и один отказ A+B. Первый пробный запуск публикационного fixture
имел неточную цитату правила; он не использован как воспроизведение дефекта.
В архив включён следующий запуск с корректным полным rule support.

## Идентичность сохранённого review и форма

`GET .../applicability` возвращает отдельный opaque concurrency token:
proposal ID, прежний точный review digest и operation ID последнего
сохранённого applicability review. Последний — авторитетная идентичность
из долговечного command journal с уникальным ключом workspace/operation ID.
Другая команда с тем же ID не может сохраниться; повтор исходной команды
возвращает прежнюю квитанцию, не выполняя review заново. Поэтому одинаковые
выборы и A→B→A не восстанавливают старый токен. Новая миграция не нужна.

Сравнение выполняется по свежей SQL-записи после существующих блокировок
репозитория, Git ref, command journal, workspace и proposal. Conflict не меняет
record, candidate, audit, журнал команд, редакцию черновика или Git HEAD.
Существующие проверки авторизации, sources, полного catalogue и точного
context не ослаблены. В тесте двух архитекторов личности задаются на границе
внутреннего авторизованного ActorContext; это не проверка нового внешнего IAM.

`ProposalView.review_digest` для точного acceptance не изменён.
`ApplicabilityView.review_digest` теперь явно документирован как токен формы;
сгенерированный OpenAPI/TypeScript обновлён без новых полей wire schema.
Открытая до обновления форма получает conflict и должна перечитать review.
Frontend remount привязан одновременно к snapshot и сохранённой review
identity; choices, причина, semantic acknowledgment и общее подтверждение
сбрасываются вместе. Pending retry хранит полную прежнюю команду с её токеном.

## Узкая граница независимого добавления

При acceptance по-прежнему требуется точное совпадение candidate, revisions,
context и полного каталога. При публикации прежнее review не переписывается
и не объявляется проверкой новой общей модели. Вместо этого воспроизводятся
неизменяемые серверные принятия и доказывается ограниченное добавление.

Положительный HTTP/PostgreSQL/Git fixture содержит до принятия A два разных
функциональных требования, два существующих компонента, доверенные роли
`sales_ingestion` и `user_query_serving`, обязательное version-1 separation
rule без исключений и sourced payroll constraint. Архитектор отдельно исключает
payroll для каждого назначения. Роли второго требования добавлены в каталог
до A, а не между принятиями. Relationships, platform/storage и ссылки
provenance на другие субъекты/решения отсутствуют. Все источники проверены.

Разрешённый путь требует одновременно:

1. Точную цепочку принятых серверных записей: successor base version равна
   predecessor accepted version, а полный base JSON — его candidate JSON.
   На каждом шаге существует ровно один successor; в конце полный JSON
   совпадает с выбранной моделью публикации.
2. Повтор строгого `validated_candidate` для каждого принятия: неизменяемые
   inputs, context manifest, pins, diff, candidate/review/accepted digests,
   source linkage, человеческие решения и аудит. Берутся все принятые записи
   задачи, включая straight-through, а не только последняя запись или check IDs.
3. Разные функциональные требования и компоненты; добавляемое назначение
   использует существующий компонент. Типизированные роли должны быть
   различны и разделены существующим обязательным формальным правилом
   `component-responsibility-separation/v1`, validator version `1`, без исключений.
4. Нет previous-proposal/feedback зависимости, цитат analysis/decision/
   relationship или непроверенных оснований. Все неоднозначные documentary
   obligations должны быть явно `not_applicable` в собственном точном review.
   Applicable либо unknown documentary scope не допускает этот способ композиции.
5. Нет relationships с этими компонентами, platform/storage links,
   provenance subject/decision links или quality-check dependencies компонентов.
6. Удаление только нового детерминированного assignment, его audit и
   выделенного view node из successor candidate восстанавливает **полный**
   неизменяемый base JSON. Прежние decisions/checks, references, revisions,
   provenance, sources, catalogue, scope и прочие поля должны совпасть целиком.

Каждое присутствующее принятое scope review проверяется отдельно; неизвестные
check IDs отклоняются. Любая ручная промежуточная правка, изменение основания,
недоказанная зависимость или невозможность воспроизвести цепочку блокирует
публикацию. Prepare и freeze используют существующие транзакции/блокировки.
Это ограниченный append proof, а не общий вывод семантической независимости
из текста, ID или отсутствия ошибки валидатора.

## Выполненные проверки

- Backend static: Ruff/format, Mypy strict, Pylint, Bandit, import contracts и
  cognitive complexity — passed.
- Backend unit: **1082 passed, 1 Windows skip**. Включены архивные DR-06,
  DR-01/04 и regression DR-02/07/09; исходные archive/annotations/baseline сохранены.
- [25 offline replays без подтверждения](review-concurrency-publication-2026-12-03/replay-without-confirmation.json)
  повторены: 0 candidate, включая DR-02/07/09 ×3. Это проверка приложения,
  а не новая model evaluation или сертификация семантической правильности.
- HTTP/PostgreSQL/Git: **56 passed** для applicability API, публикационной
  последовательности и acceptance transactions. После структурного упрощения
  chain helper публикационные **5 passed** повторены. Эти 5 входят в 56.
- UI: red **2 failed / 3 passed**, green **5 passed**; полный frontend
  **196 passed**. Lint, format, TypeScript, API contracts и build — passed.
- Repository static: actionlint, typos, YAML, Markdown и local links — passed.
- Обычный acceptance entrypoint остаётся покрыт: явное scope/semantic
  подтверждение → ready → атомарное принятие → отдельная публикация.
  Три настоящих архивных DR-06 по-прежнему не принимаются без обязательного
  support; исторический source/preflight boundary контролируется, как описано
  в [предыдущем отчёте](architect-applicability-2026-12-03.md).

Refetch проверен React Testing Library/MSW; новый живой браузерный прогон
этого follow-up не выполнялся. Предыдущие browser trace/screenshots сохранены
как исторические evidence своего SHA. Новая последовательность A+B проверена
через настоящие HTTP, PostgreSQL и Git с fake design generator.

## Доставка и ограничения

На момент проверки live feature ref оставался `949480c`, main —
`1d4324ba985ef5635cf33f0d1018357bbc6b6c80`. Main/#33/#35 уже входят в ancestry
через `6b7c3fe8746ee73e018c8f43895e0c0ad79a03b8`; новый merge/rebase не нужен.
PR base остаётся `codex/architecture-design-6a`
(`37094473c11a7ccaf36c320fdd8fc22de9850224`). Retarget и merge не выполнялись;
для доставки в main требуется координация родителя и независимый delta review.
CI исходного `949480c` завершился success, run
[47167780000](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/47167780000).
Это не результат CI нового delivery HEAD.

Неподдержанные независимые изменения остаются блокирующими; UI пересмотра
уже принятого решения не добавлен. Человеческая оценка достаточности не
становится доказательством SLA. Model/transport/strict response schema и
publication protocol не менялись. Live/paid inference requests: **0**.
Fake controls и replay не являются метрикой Gemini. Код готов к маленькой
отдельно разрешённой actual-model проверке; она здесь не выполнялась.
