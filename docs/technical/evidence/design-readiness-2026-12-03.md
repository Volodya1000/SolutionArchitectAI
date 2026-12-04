# DR-06: проверка готовности предложения в PR #34

**Дополнительное ревью выявило merge blocker области применения:** guard
блокирует и посторонние unscoped constraints из каталога. DR-01/04 также
потеряли ready. [Проверка смешанного каталога и минимальный следующий scope](design-readiness-scope-2026-12-03.md).
Эти случаи не объявлены семантически корректными false negatives.

Три фактических окончательных ответа из неизменённого `final-full.zip` на исходном
коде давали `ready` и проходили повторную проверку кандидата при принятии. После
исправления они требуют ввода архитектора, без candidate/diff. Новых запросов
к Gemini или другим модельным endpoint не было. Модель, prompt, transport,
строгая `DesignResponse` и протокол публикации не менялись.

## Исходные данные и причина

- Исходный HEAD #34: `160fe75a7490f9c42cfe3bba88838f684b8cea06`.
- Исходный SHA архива: `0278e0c861cd6cd5a6b4e37c4aece00b7ef07a78894c3943b8da0659f95fd5f0`.
- Все три финальных payload побайтно совпадают:
  `ec9a2ea15392c70f677d4b7d249dd1423746e0cf3b94d18cb7d431f3413b2bd7`.
  Каждый наблюдаемый input/ContextPack воспроизведён отдельно и совпал с архивом.
- Не изменены прежние archive, corpus, manifest, annotations и отчёт от 2 декабря.

В rationale есть R-01 revision 7 и факт обязанностей выбранного компонента.
Нет полной цитаты R-06 revision 3 (отложенная доставка при недоступности источника)
и ARCH-02 revision 4 (обязательное разделение загрузки и обслуживания запросов).
Утверждение о полном выполнении требований не доказывает минутный SLA.

`validate_design` проверял разрешимость aliases, точность отдельных цитат,
выбранное требование, наличие цитаты обязанностей и известную role policy.
Он не устанавливал полноту обязательных оснований. `preview` затем строил
кандидат, а `ai_provenance` автоматически добавлял все mandatory rules даже
при отсутствии цитат модели. Принятие воспроизводило тот же permissive preview.

## Изменение и границы автоматизации

Новая прикладная проверка выполняется в `preview` после прежних проверок
существующих решений/необходимости создания, до построения кандидата. Принятие
воспроизводит этот же preview через `validated_candidate`, в том числе повторно
внутри атомарного сохранения. Нельзя принять старый `ready` в обход нового guard.
Карточка показывает все обнаруженные основания с ID/revision и пробелами.
Автоматическое добавление mandatory rules в provenance удалено.

Проверки разделены:

- Известное основание должно иметь полную цитату текущей редакции в **rationale**.
  Точное упорядоченное соединение нескольких цитат того же record допустимо для
  длинного текста. Частичная цитата, упоминание кода, alternative/candidate-only
  citation, иной revision или analysis alias не заменяют это основание.
- SourcePin должен быть verified и совпадать с текущим каталогом. Полный текст
  должен присутствовать в непрерывной цитате источника. Это побайтная проверка
  traceability, не проверка смысла утверждения. Основания, требующие смыслового
  связывания разных fragments/перефразирования, остаются для архитектора.
- Применимость formalized separation rules определяется только существующим
  `component-responsibility-separation/v1`, явной ролью выбранного требования
  и declared roles. Неприменимое typed правило не блокирует предложение и не
  добавляется в provenance. Documentary exceptions не интерпретируются автоматически.
- В существующем Domain нет typed зависимости требования от другого constraint
  и нет typed области free-text rules. Поэтому дополнительные CONSTRAINT/
  NON_FUNCTIONAL в замороженном каталоге задачи и mandatory rules без пригодной
  formalization явно требуют определения области и достаточности оснований.
  Это относится к данному назначению в данной задаче; обычное постороннее
  FUNCTIONAL требование не объявляется обязательным по наличию в каталоге.
  Статус `needs_review` не доказывает неприменимость ограничения.

R-06 распознаётся как constraint, ARCH-02 — как mandatory rule. Их применимость
к конкретному назначению **нельзя формально установить по архивным typed данным**.
Guard сообщает эту неопределённость отдельно от отсутствия полных цитат. Он не
превращает упоминание R-06 в R-01 в исполняемую зависимость. Добавление всех
настоящих цитат к архивному ответу не устраняет неизвестную применимость и не
доказывает SLA. IDs/коды/названия сценария в production policy отсутствуют.

## Воспроизведение

[До](design-readiness-2026-12-03/before.json) и
[после](design-readiness-2026-12-03/after.json) содержат входные hashes, исходный
и новый verdict, наличие candidate и diagnostics. Replay охватывает все
доступные окончательные ответы архива, включая DR-02/07/09.

```sh
uv run --locked --project backend python -m tools.design_evaluation.replay_readiness /tmp/readiness.json
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/unit/test_design_readiness.py -q
```

[Baseline review envelopes](design-readiness-2026-12-03/baseline-reviews.zip)
созданы исходным application code из трёх настоящих ответов. Это **новые
синтетические in-memory оболочки replay**, не исторические записи SQL.
На исходном коде `validated_candidate` воспроизводит каждый candidate;
на новом — отклоняет каждый с `proposal_review_conflict`.

Для воспроизведения оболочек нужно поставить `backend/src` отдельного checkout
точного исходного SHA первым в `PYTHONPATH`, текущий корень репозитория — вторым,
и из нейтрального cwd запустить `python -m tools.design_evaluation.replay_reviews
/tmp/baseline-reviews.zip`. Скрипт отказывается сохранять их на исправленном коде.

[Red на точном baseline](design-readiness-2026-12-03/red.txt),
[red для длинного основания](design-readiness-2026-12-03/long-fact-red.txt) и
[green](design-readiness-2026-12-03/green.txt) фиксируют регрессионные проверки.
Дополнительное [red-воспроизведение](design-readiness-2026-12-03/representation-red.txt)
проверяет, что дополнительная оригинальная формулировка не скрывает уже
подтверждённую полную нормализованную цитату. Итог: 26 readiness tests проходят;
на точном исходном коде 22 падают и четыре нормальных контроля проходят.

## Проверка и интеграция

Проверен код `138bde3672cbbb57fbfdb78e2a26b119464dd478` вместе с main
`1d4324ba985ef5635cf33f0d1018357bbc6b6c80` (merge #35). Изолированный integrated
tree: `f74f55b1ec58bcd4fe7919605c45b67216449724`. В simulation сохранены обе записи
CHANGELOG и точный main Dockerfile fake-llm. Эти два конфликта не применялись
к опубликованной истории PR. База #34 остаётся `codex/architecture-design-6a`.

- backend-static прошёл, включая strict Mypy, Ruff, Pylint, Bandit и 6 import contracts.
- backend-unit: **1062 passed, 1 Windows-only skip**.
- real PostgreSQL/Git/HTTP: **51 passed**, два прежних Alembic deprecation warnings.
- Локальные Markdown links и `git diff --check` прошли.

[Refs, hashes и результаты](design-readiness-2026-12-03/verification.json),
[полные журналы checks](design-readiness-2026-12-03/checks.zip) и
[точный integrated patch/tree manifest](design-readiness-2026-12-03/integrated-code.zip)
позволяют воспроизвести проверенный код. Patch применяется с `--index` поверх
указанного tested code commit; `git write-tree` должен дать указанный tree.
Последующий коммит delivery содержит только evidence/docs. Точный final HEAD
и его обязательный CI указаны в описании PR, отдельно от результатов simulation.

HTTP positive control использует собранный `create_app()`, импортированный
analysis и настоящие source bytes, PostgreSQL и Git. Два одновременных запроса
к обычному `/accept` дают одну редакцию черновика; Git HEAD меняется только
после отдельной публикации. Повтор принятия после публикации идемпотентен.
Генератор этого контроля — deterministic fake: это проверка приложения,
**не показатель качества Gemini**.

Отрицательный HTTP replay использует те же архивные responses и сохранённые
baseline candidates, переупакованные для disposable chat/task. Граница
source/preflight контролируется: архивные document UUID не загружались в эту
SQL-базу. Проверяется остановка normal acceptance route до append; проверка
исходных архивных bytes через реальные document store UUID этим не заявляется.
[Red HTTP](design-readiness-2026-12-03/route-red.txt) достигает `git_head_conflict`
после успешной проверки кандидата; [green HTTP](design-readiness-2026-12-03/route-green.txt)
для всех трёх останавливается с `proposal_review_conflict` до append.

Остаются человеческая оценка смысла и SLA, typed формализация области
ограничений/исключений, raw-выбор Gemini в DR-07 и автономность DR-02. Новый
real-Gemini → browser/SVG прогон не выполнялся. Merge не выполнялся.
