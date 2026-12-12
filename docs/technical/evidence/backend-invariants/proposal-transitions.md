# Завершение защиты ProposalState в PR #74

Исходное состояние: `d500168061fa4ca7090210e9d44278383da4bed5`.
Исправления ограничены proposal policy, состоянием, совместимой карточкой и writer.
Frontend, REST/OpenAPI/SSE, storage JSON, схема БД и зависимости не изменены.

## Закрытые замечания

- [x] P1: единая таблица переходов в `domain/proposals.py`; lifecycle, карточка,
  внутреннее состояние и persistence используют эту политику.
- [x] P1: принятие сохраняет identity/basis и весь ранее проверенный generation,
  включая candidate/review digests, diff, объяснение и evidence.
  Одновременная подмена кандидата и согласованного receipt отвергается.
- [x] P1: результат принятия, receipt и audit нельзя переписать после завершения.
- [x] P1: REJECTED требует непустую после `strip()` причину и полный audit.
  Сервис использует то же правило для сохранения прежнего HTTP error code.
- [x] P2: `ProposalState.__post_init__` больше не вызывает `to_view()`.
  Чистые generation/decision invariants общие для состояния и карточки;
  структура wire-полей и их чтение остаются ответственностью mapper/DTO.
- [x] Проверка преемника выполняется до изменения SQL row и записи receipt.
  Decision writer самостоятельно получает актуальную row под `FOR UPDATE`;
  прежние command/task/Git locks, транзакции, авторизация и replay сохранены.

## Матрица и законные сценарии

| Сценарий | Исходное состояние | Допустимые результаты |
| --- | --- | --- |
| Генерация | RUNNING | READY, NEEDS_INPUT, INVALID, ALREADY_ACCOUNTED, STALE |
| Проверка применимости | READY, NEEDS_INPUT | READY, NEEDS_INPUT |
| Принятие / отклонение | READY | ACCEPTED / REJECTED |
| Отмена | RUNNING | CANCELLED с audit человеческой отмены |
| Сбой / восстановление после перезапуска | RUNNING | FAILED / INTERRUPTED |
| Устаревание проверенной базы | READY | STALE; добавляется диагностика и сравнение базы |
| Замена новым предложением | READY, NEEDS_INPUT, INVALID, STALE, FAILED, INTERRUPTED, CANCELLED | SUPERSEDED |

Повторная генерация после отмены/сбоя создаёт новое предложение с parent reference,
а прежнее становится SUPERSEDED. Она не возвращает прежний идентификатор в READY.
ACCEPTED, REJECTED, ALREADY_ACCOUNTED и SUPERSEDED не имеют исходящих переходов.
Обновление actions при неизменном результате допускается для любого состояния.

Обычный writer не может заменить generation даже при READY → READY.
`save_applicability` явно передаёт `ProposalTransition.APPLICABILITY`;
только этот сценарий разрешает пересчёт кандидата после генерации.
READY → NEEDS_INPUT и NEEDS_INPUT → READY сохранены в этом сценарии.
Принятие после review связано уже с новым проверенным digest; старый receipt не подходит.
Identity/basis и прежнее человеческое решение неизменяемы также при review.
Сохранённая проверка применимости следует существующему SQL guard: её результатом
может быть READY или NEEDS_INPUT. Иные preview outcomes относятся к генерации
и вычисляемой диагностике чтения; SQL guard не изменяется и не ослабляется.

## Воспроизведения и тесты

До изменения product-кода новые тесты дали **17 failed** с `DID NOT RAISE`:
9 обходов CANCELLED/FAILED/INTERRUPTED → READY через replace/model_copy/constructor,
4 подмены результата при принятии и 4 отклонения без содержательной причины.
[Команда, имена случаев и SHA-256 исходного лога](proposal-red.json).

`backend/tests/unit/test_proposal_transition_policy.py` содержит полную независимую
матрицу 12 × 12 для обычной записи и 12 × 12 для applicability. Каждый случай
проверяет и `validate_successor`, и общий persistence writer; неуспешная запись
сохраняет исходную row. Дополнительно проверяются все 48 комбинаций status/action
как с enum, так и с прежними строковыми значениями действий,
подмена receipt/проверенного результата, неизменность завершённого принятия,
законный пересчёт кандидата и принятие после review.

Проверки SQL-транзакций, idempotency, конкурирующих решений, отмены/finish,
recovery и applicability остаются в существующих integration suites и полном CI.
Новые комбинации чистых правил проверяются unit-тестами без PostgreSQL.

## Исторические записи и контракты

`backend/tests/fixtures/backend_refactor/proposal-decisions.json` снят исполнением
сериализатора из исходного `d500168`, в отдельном каталоге с проверкой import path.
RUNNING, READY, REJECTED, CANCELLED и ACCEPTED читаются и сериализуются побайтово
одинаково; причина, полный audit и receipt сохраняются. Это архивные форматы
старого кода, а не выдаваемые за production данные новые записи.

Сервис до исправления уже требовал reason при reject; валидные прежние отклонения
совместимы без миграции/backfill. Удаление reason или любого поля audit из архивного
REJECTED приводит к `proposal_snapshot_corrupt`. Причина/актор не выдумываются,
повреждённый архив не выдаётся за достоверное решение.

Полный экспорт OpenAPI сохранил SHA-256
`2d7c34f768ac5aa5971464e11ead788d4c7c71683703d76d6da8c9d0c9174907`.
Публичные import paths enum сохранены совместимыми aliases.
Порог coverage и существующие assertions/gates не ослаблены.
Прежняя fixture для теста terminal copy получила обязательную причину.
Три проверки исторического источника теперь создают FAILED через `fail()`,
а не через завершение генерации `finish()`; добавлен assert фактического FAILED.
Бизнес-ожидания и исходные assertions сохранены, в том числе гонка accept/reject.

Дополнительные отрицательные проверки охватывают все frozen command projections,
запись под чужим proposal/task/chat/parent identity, поздний restart после завершения,
подмену сравнения базы после принятия, неверные внутренние lifecycle values,
утраченный draft и смену подтверждённого Git HEAD. Два реальных HTTP/PostgreSQL
случая проверяют прежние ошибки отсутствующей причины/устаревшего review digest
и точную неизменность кандидата и command journal после отказа.
Проверены повреждённый applicability audit и parent snapshot, сохранение feedback
при повторе FAILED/INTERRUPTED/CANCELLED без результата и запрет замены чужого
chat/requirement/scope. Product-код ради coverage не менялся.

## Проверки поставки

Добавлены **424 случая**: 422 unit и 2 integration. Последние затронутые unit-файлы:
**437 passed**, 5.95 s с coverage; новые HTTP/PostgreSQL отказы — **2 passed**, 4.98 s.
Предшествующий полный локальный backend-unit — **2057 passed,
1 платформенный skip**, 89.28 s. После разделения функций по лимиту cognitive
complexity целевые **504 случая passed**; лимит 12 сохранён.
Backend-static пройден штатной `tools.quality` командой: Ruff/format, strict Mypy,
Pylint 10.00, Bandit, cognitive complexity и все 11 import contracts.
После сохранения совместимости строковых действий отдельно проверены обе гонки
accept/reject и accept/revise и три случая чтения исторического источника:
**5 passed**, 6.98 s, настоящий PostgreSQL и независимые транзакции.
Полный CI запускается обновлением существующей ветки. Окончательные результаты, coverage и точный проверенный SHA
фиксируются в [описании PR #74 и checks](https://github.com/Volodya1000/SolutionArchitectAI/pull/74).
Предыдущий успешный CI на `d500168` не считается проверкой этих исправлений.
