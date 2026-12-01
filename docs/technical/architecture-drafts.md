# Архитектурный черновик и Git-публикация через API — 4A/4B

[Контракт Domain](domain-model.md) · [Roadmap](pull-request-roadmap.md)

Черновик принадлежит задаче серверного Workspace. PostgreSQL разрешает цепочку
Task → Project → Workspace; `local_actor.workspace_id` задаёт доступную область,
`can_write` — право записи. Две задачи одного Workspace независимы; неизвестная
задача и другой Workspace возвращают 404, запись без права изменения — 403.
Dishka создаёт новый task-bound ActorContext, не меняя APP singleton.
Перед миграцией существующей БД администратор явно задаёт Workspace в конфигурации;
ID из JSON не используется для backfill или выбора репозитория.
Это локальная модель доступа, а не production IAM.

Python Domain содержит общие системы, компоненты, платформы, данные, интерфейсы,
отношения, источники, решения и виды. Проекции разрешают имена по общему `object_id`.
Узлы, линии, Include, группы, координаты, подписи и масштаб принадлежат виду.
Удаление используемого объекта или включённого вида отклоняется с перечнем использований.
Удаление отображения через `put_view` не удаляет общий объект.

`PUT` импортирует сохранённую модель; `POST /commands` выполняет предметные команды
и сразу сохраняет новую редакцию. `expected_version` защищает от потери параллельных
правок: устаревший запрос получает 409 `draft_version_conflict`.
Команды пакета атомарны. Ошибка адресации команды не сохраняет частичный результат.
Структурно ошибочный кандидат сохраняется с `validation.valid=false`.

Каждая сохранённая редакция неизменяема; доступны текущая, историческая и последняя
структурно корректная редакции. Диагностика фиксируется при сохранении: изменение
валидатора не переписывает исторический результат. Некорректный JSON в `model_json`
сохраняется буквально в UTF-8 байтах, включая нулевые символы.
Некорректная HTTP JSON-обёртка получает 422 до выполнения команды. Если Domain нельзя
восстановить, сначала нужен исправленный импорт; отсутствующий конец связи исправляется
обычной командой `set_relationship_target` или `put_relationship`.

Ответ содержит `entity_id`, `field`, `code`, `message` для структурных ошибок.
`validation.scope=structure`, `architecture_rules=not_checked` не означают согласование.
Происхождение, `quality`, `approval` и предметные `Decision` хранятся отдельно.
Изменение объекта/связи сохраняет ID и происхождение, снимает актуальность зависимых
результатов до транзитивного замыкания, включая циклы. Импорт не может обойти это
присланными `confirmed/approved`: effective model находится в `canonical_json`,
исходный ввод сохраняется отдельно в `raw_json`. Результаты и основания проверок
остаются с `stale`; статус accepted у Decision сохраняется независимо от approval.
Локальные координаты затрагивают только renderer/layout-проверки. Независимые
результаты сохраняются. Автор сохранения берётся из серверного контекста.

Runtime-формат имеет `format_id=saa-runtime`, `schema_version=1.1`. Он содержит
требования и их evidence/coverage, правила, проверки и immutable AnalysisSnapshot.
Это отдельный формат приложения, а не документарный `record_type` эталона.
Runtime 1.0 читается через чистую миграцию: исходные байты и историческая диагностика
не переписываются, отсутствующие evidence и успешные проверки не выдумываются.
Legacy requested становится pending, approved без проверяемых inputs — stale.
Адаптер явно отображает корневую модель
и типизированные значения Domain; схема эталона не генерирует предметные классы.
Неизвестная версия, duplicate keys и пропущенные поля диагностируются при восстановлении.
Сериализация использует UTF-8, два пробела, сортировку ключей и завершающий newline;
каталоги/наборы ссылок сортируются по ID, порядок дерева и точек линий сохраняется.
Времена снимков берутся из сохранённых записей; сериализация не подставляет текущее время.
Метаданные редакции хранятся отдельно.

## Scope и принятый анализ

- `POST /api/projects/{project_id}/tasks` принимает только operation_id/title и
  сохраняет task и initializing journal одной транзакцией, затем создаёт ветку
  атомарно с проверкой main. Ответ 201 содержит исходную серверную привязку.
- `GET /api/tasks/{task_id}` возвращает серверную привязку задачи. Repository/ref/actor
  нельзя выбрать через клиентскую обёртку. `workspace_mismatch` сохраняется как
  ошибочный черновик и не продвигает last_valid.
- `POST /api/tasks/{task_id}/architecture-draft/import-analysis` принимает
  operation_id, expected_version, run_id, expected_cycle и expected_resume_version.
  Частичный или сменившийся анализ получает конфликт. Registry сохраняет исходные
  UUID требований; изменение текста/evidence даёт новую revision, no-op сохраняет её.
- `GET /api/tasks/{task_id}/architecture/analyses/{run_id}/artifacts/{artifact}?cycle=0`
  читает initial A-01/A-06/A-07 из одной immutable draft revision. Поздние изменения
  SQL или текущего черновика не меняют этот ответ. Источник проверяется по настоящим
  оригинальным bytes, parse, fragment, locator и quote; symbolic IDs недостаточны.

`base_head` старых черновиков остаётся NULL после миграции и сохранения при уже
заданном task HEAD. Принять начальную базу сможет только явная проверяемая человеком
команда base-review/accept-base; молчаливого присвоения нет. Состояние reconciliation_required
блокирует запись только в затронутую задачу, сохраняя независимые задачи, документы и чаты.

Git-публикация, Operation Journal и recovery описаны в
[контракте публикации](architecture-publication.md). [Этап 5](architecture-diagrams.md) позволяет открыть сохранённый вид через PlantUML.
Публикация и итоговое согласование с merge остаются отдельными действиями. AC-06, AC-11 и AC-17 остаются partial.

## Воспроизводимая приёмка

Запустить backend этой ветки обычным способом из [README](../../README.md).
Swagger доступен на `/docs`, операции находятся в группе **Architecture drafts**.
Ниже Bash, `curl` и `jq`; в PowerShell можно выполнять те же HTTP-запросы через Swagger.
Все команды запускаются из корня checkout. `API` можно изменить под опубликованный порт.

```bash
API=http://localhost:8000/api/tasks/10000000-0000-4000-8000-000000000002/architecture-draft
WORKSPACE=10000000-0000-4000-8000-000000000004 # Должен совпадать с серверной конфигурацией.
mkdir -p .build/pr4a-demo
curl -sS "$API" > .build/pr4a-demo/current.json
VERSION=$(jq -r '.version // 0' .build/pr4a-demo/current.json)
jq -n --argjson v "$VERSION" --arg workspace "$WORKSPACE" \
  --rawfile model backend/tests/fixtures/pr4a/reporting-draft.json \
  '{expected_version:$v,model_json:($model|fromjson|.workspace_id=$workspace|tojson)}' > .build/pr4a-demo/import.json
curl -sS -X PUT "$API" -H 'Content-Type: application/json' \
  --data-binary @.build/pr4a-demo/import.json > .build/pr4a-demo/draft.json
jq '{version,last_valid_version,validation}' .build/pr4a-demo/draft.json
```

Ожидается HTTP 200, `valid=true`, `issues=[]`: 31 общий объект, 26 связей,
источники, шесть решений, две папки и два вида из эталона отчётности.
ID, основания, версии/хеши источников и предметные свойства сохранены.
Начальные координаты заданы для приёмки: документарный пример использует auto layout.

### Общий компонент и локальные координаты

```bash
OBJECT=$(jq -r '.model.objects[] | select(.name=="Сервис формирования отчётности") | .id' .build/pr4a-demo/draft.json)
VIEW1=$(jq -r '.model.views[0].id' .build/pr4a-demo/draft.json)
VIEW2=$(jq -r '.model.views[1].id' .build/pr4a-demo/draft.json)
NODE=$(jq -r --arg id "$OBJECT" '.model.views[0].nodes[] | select(.object_id==$id) | .id' .build/pr4a-demo/draft.json)
curl -sS "$API/views/$VIEW2" > .build/pr4a-demo/view2-before.json
jq -n --argjson v "$(jq .version .build/pr4a-demo/draft.json)" \
  --arg object "$OBJECT" --arg view "$VIEW1" --arg node "$NODE" \
  '{expected_version:$v,commands:[
    {kind:"rename_object",object_id:$object,name:"Сервис отчётности 4A"},
    {kind:"move_view_node",view_id:$view,node_id:$node,x:123,y:456}
  ]}' > .build/pr4a-demo/edit.json
curl -sS -X POST "$API/commands" -H 'Content-Type: application/json' \
  --data-binary @.build/pr4a-demo/edit.json > .build/pr4a-demo/edited.json
curl -sS "$API" > .build/pr4a-demo/reopened.json
for view in "$VIEW1" "$VIEW2"; do
  curl -sS "$API/views/$view" | jq --arg id "$OBJECT" '.nodes[] | select(.object_id==$id)'
done
curl -sS "$API/views/$VIEW2" > .build/pr4a-demo/view2-after.json
diff <(jq '.view' .build/pr4a-demo/view2-before.json) <(jq '.view' .build/pr4a-demo/view2-after.json)
```

Оба ответа показывают прежний `object_id` и имя «Сервис отчётности 4A».
В первом виде `(123,456)`, во втором прежние координаты. `diff` пустой.
Локальная подпись, если задана, возвращается как `label` с `has_label_override=true`;
`name` всегда содержит актуальное общее имя.

### Ошибка, повторное открытие, исправление

```bash
REL=44444444-4444-4444-8444-444444444444
MISSING=55555555-5555-4555-8555-555555555555
jq -n --argjson v "$(jq .version .build/pr4a-demo/reopened.json)" \
  --arg id "$REL" --arg source "$OBJECT" --arg target "$MISSING" \
  '{expected_version:$v,commands:[{kind:"put_relationship",relationship:{
    id:$id,name:"Приёмочная связь",kind:"association",source_id:$source,target_id:$target,
    provenance:{kind:"manual",author:"Архитектор",basis:["Приёмка 4A"]}
  }}]}' > .build/pr4a-demo/broken.json
curl -sS -X POST "$API/commands" -H 'Content-Type: application/json' \
  --data-binary @.build/pr4a-demo/broken.json > .build/pr4a-demo/broken-saved.json
curl -sS "$API" | jq '{version,last_valid_version,validation}'
curl -sS "$API/last-valid" | jq '{version,validation}'
jq -n --argjson v "$(jq .version .build/pr4a-demo/broken-saved.json)" \
  --arg id "$REL" --arg target "$OBJECT" \
  '{expected_version:$v,commands:[{kind:"set_relationship_target",relationship_id:$id,target_id:$target}]}' \
  > .build/pr4a-demo/fix.json
curl -sS -X POST "$API/commands" -H 'Content-Type: application/json' \
  --data-binary @.build/pr4a-demo/fix.json | jq '{version,last_valid_version,validation}'
```

Ошибочный черновик: HTTP 200, `valid=false`, `entity_id=$REL`, `field=target_id`,
`code=missing_reference`, сообщение содержит отсутствующий ID. `/last-valid` возвращает
предыдущую корректную редакцию. Исправление: HTTP 200, `valid=true`, `issues=[]`.
Ошибочная редакция остаётся читаемой через `/revisions/{version}`.

### Повреждённые данные и повторная сериализация

Использовать текущий `version` в `PUT` и передать в `model_json`:

- `"{"` — `invalid_json`; исходная строка сохраняется.
- `"{\"schema_version\":\"1.0\"}"` — `invalid_shape`, пути обязательных полей.
- JSON с повторённым `schema_version` — `duplicate_key`.
- Снимок с повторённым объектом и тем же ID — `duplicate_id` с ID объекта.
- Неизвестную `schema_version` — `unsupported_version`, исходный снимок сохраняется.

После каждого сохранения открыть `GET` и `/last-valid`. Последняя корректная редакция
не меняется. Восстановление ID, связей, дерева, ошибка пропущенного поля конкретного
объекта и byte-stable round-trip дополнительно покрыты автоматическими тестами.
Для ручной проверки повторить `PUT` с `model_json`, равным `canonical_json` корректной
редакции: `canonical_json` в ответе должен совпасть побайтово. Метаданные редакции
`version` и `created_at` при этом изменятся.

## Требования, факты и идентичность evidence

Категория RequirementView не преобразует требование в объект. ImportAnalysis
сохраняет все принятые требования с исходными UUID, текстами, категориями и evidence;
изменение категории при новом принятом цикле создаёт новую Requirement revision.
Факты создаются явно через `put_object` с отдельным UUID, provenance.kind=source_fact,
requirement_refs (UUID/revision) и соответствующими source_ids. Повторный импорт
не создаёт и не переименовывает такие объекты автоматически.

Document UUID/version UUID/SHA задают неизменяемую версию оригинала. SourcePin ID
дополнительно связан с точными fragment UUID, locator и quote. Для новых pins это
UUIDv5 от версионированного canonical evidence envelope; status/reason и display
path/section/alias в него не входят. Locator section/path относятся к locator,
а не к display-полям pin. Parser version и parse digest проверяются отдельно;
inline evidence с тем же ID обязано совпасть с каталогом по всему этому набору.
Legacy document-only Source не доказывает fragment evidence и требует явной привязки.
Проверка источника не меняет исходный evidence_status и не подтверждает архитектуру.

Миграция 0013 добавляет PostgreSQL trigger BEFORE UPDATE OR DELETE к
architecture_draft_revisions. Новые сохранения, recovery и accept-base должны
добавлять редакции; raw_bytes/canonical_json/validation_json/base_head старых
редакций остаются неизменными, включая данные, перенесённые с 0010.

SourcePin с полными fragment/locator/quote получает content identity; Domain
проверяет её и в каталоге, и в inline evidence. Исторические documentary aliases
без полного фрагмента сохраняются как непроверенные metadata, не как доказательство.
Они не могут получить current passed результата immutable_source_pin v2 и не проходят
публикационную проверку до явной привязки к реальному фрагменту.

Source checks v2 используют общий SHA-256 input digest по точному evidence,
parser/parse digest и immutable metadata документа. Display path/section/alias
и исходные contextual status/reason в него не входят. CheckResult связывает этот
вход с одним source_id, SubjectRef и evaluated_scope; подмена цитаты, фрагмента,
локатора или digest не оставляет current passed проверку структурно корректной.
