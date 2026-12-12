# Scope follow-up: PR #34 остаётся заблокирован для merge

Проверен точный HEAD `2912bfe1d22ac9c2824f8c665a5bdedae1589c39`.
**Guard блокирует по наличию unscoped constraint/mandatory documentary rule
в каталоге задачи. Без нового явного контракта применимости безопасно сузить
это поведение по имеющимся данным нельзя. Production code не изменён.**

В прежних [before](design-readiness-2026-12-03/before.json) /
[after](design-readiness-2026-12-03/after.json) 25 replay изменились с 9 ready
на 0 ready: кроме DR-06 затронуты все три повтора DR-01 и DR-04.
Это существенное расширение scope исправления. Оно не доказывает, что DR-01/04
семантически корректны или являются подтверждёнными false negatives.

## Что именно изменилось

Во всех девяти повторно проверенных payload выбран существующий загрузчик.
Их исходные ContextPack совпадают с архивом; `validate_design` проходит.
Текущий preview даёт два `support_applicability_unknown`, без candidate/diff.

| Case ×3 | Выбранное требование | Выбранный компонент | Rationale цитирует ARCH-02 | Typed роль / scope-link | Диагностика                           |
| ------- | -------------------- | ------------------- | -------------------------- | ----------------------- | ------------------------------------- |
| DR-01   | R-01 revision 2      | Кедр-14             | Да, полная текущая цитата  | Нет / нет               | R-06 и ARCH-02: applicability unknown |
| DR-04   | R-01 revision 2      | Клён-64             | Да, полная текущая цитата  | Нет / нет               | R-06 и ARCH-02: applicability unknown |
| DR-06   | R-01 revision 7      | Ольха-56            | Нет                        | Нет / нет               | R-06 и ARCH-02: applicability unknown |

В каждом каталоге R-06 revision 3 — CONSTRAINT о недоступности источника и
допустимой отложенной доставке. Полной rationale-цитаты R-06 нет во всех девяти
ответах. ARCH-02 revision 4 — mandatory rule разделения загрузки и обслуживания
запросов; formalization имеет `not_run`, validator/expression отсутствуют.
`scope.context` пуст, у компонентов есть текстовые responsibilities, но нет
typed role. `scope.selected_object_ids` содержит каталог задачи; applicability
relation с requirement/rule в нём не задана. В DR-06 дополнительно есть R-09 о
CSV, категория FUNCTIONAL: он не создаёт этой диагностики.

Итак, для DR-01/04 полная цитата ARCH-02 уже есть, но это не снимает неизвестную
применимость. Для DR-06 добавляется также отсутствующая цитата ARCH-02.
Ни точность цитаты, ни проверка source bytes не доказывают SLA/полное выполнение.

## Реалистичный смешанный контроль

Синтетический источник задаёт Telemetry Loader: ежедневную загрузку, отложенную
доставку при недоступности источника, сохранение недоставленных записей и отсутствие
обслуживания запросов. Отдельный Personnel Archive хранит payroll records.
Выбран только telemetry view/loader; источники реально разобраны DocumentParser,
pins verified, модели проходят Domain validation. Это локальный контроль данных,
без модели, SQL или сети. Семантические метки «относящийся/посторонний» заданы
автором контроля и не подставляются в приложение как новый scope-контракт.

В базовом каталоге два formalized role rules: telemetry ingestion/query separation
применимо; payroll storage/query separation по существующему role validator
неприменимо. Полные цитаты и typed роли поддерживают базовый proposal.

| Изменение относительно базового контроля                                                   | Результат текущего кода                                             |
| ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------- |
| Только два typed rules, применимое правило процитировано                                   | ready, candidate есть; неприменимое правило не блокирует            |
| Добавлено только unscoped требование хранить payroll records семь лет, полная цитата есть  | needs_input: applicability unknown                                  |
| Добавлено только unscoped условие deferred telemetry delivery, полная цитата есть          | needs_input: applicability unknown                                  |
| Оба требования в каталоге, все полные цитаты есть                                          | needs_input: два applicability unknown                              |
| Оба требования есть, модель не процитировала их                                            | needs_input: два applicability unknown с отсутствующей traceability |
| Добавлено только mandatory documentary правило неизменяемости payroll archive, цитата есть | needs_input: applicability unknown                                  |
| Убрана цитата заведомо применимого typed rule                                              | needs_input: mandatory_support_missing                              |

Таким образом, intended positive в смешанном каталоге не проходит. Нельзя
объявить его автоматически пригодным по текущему Domain: условие telemetry
и посторонний payroll constraint представлены одной структурой без scope.
Тест с каталогом без unscoped constraints доказывал сохранение ограниченного
положительного пути, но не достаточность политики для смешанного каталога.

## Почему узкого безопасного исправления нет

`requirement_readiness_issue` проверяет category любого дополнительного
CONSTRAINT/NON_FUNCTIONAL; `readiness_issues` обходит весь frozen catalog.
`rule_readiness_issue` аналогично блокирует mandatory rule, если существующий
role validator не определил применимость. Это не проверка связи с выбранным
requirement/component/view. Полная цитата не меняет ветвление.
Ветви находятся в [design_readiness.py](../../../backend/src/solution_architect_ai/application/internal/architecture/applicability/readiness.py),
существующая role policy — в [design_rules.py](../../../backend/src/solution_architect_ai/application/internal/architecture/applicability/roles.py).

В текущем Domain у Requirement нет зависимости от другого requirement и
applicability scope. `RequirementCoverage.subject_ids` не имеет реализованного
контракта исключительной применимости: потребители только сохраняют/упорядочивают
значения. Decision requirement/subject refs описывают основания и предмет решения,
но не являются исчерпывающим разрешением игнорировать все остальные ограничения.
CheckResult содержит общие status/refs/validator/digest, однако существующий
source checker проверяет source identity, а не полноту/применимость обязательств.
RuleException scope IDs также не доказывают общее исключение остальных правил.
Формы записей: [requirements.py](../../../backend/src/solution_architect_ai/domain/architecture/requirements.py),
[checks.py](../../../backend/src/solution_architect_ai/domain/architecture/checks.py).

Имена, упоминания кодов в R-01, совпадения source IDs, selected_object_ids,
роли разных требований или совпадение свободного текста нельзя превратить
в исключение без новой подтверждённой семантики. Blanket allow для unscoped
материала потерял бы защиту применимых и скрытых ограничений. Такой правки нет.

Минимальный следующий scope: явное архитекторское решение о применимости,
привязанное к selected requirement revision, component/assignment scope,
редакциям рассматриваемых constraints/rules и verified sources. Оно должно
указывать applicable / not applicable / unresolved и полноту рассмотренного
каталога. Изменение scope, catalogue или source revision делает решение stale.
Существующие CheckResult metadata можно использовать только после определения
versioned validator/trust/completeness контракта; произвольный PASSED/NOT_APPLICABLE
с набором refs таким контрактом сейчас не является. Unresolved/нерассмотренный
материал остаётся fail-closed, применимые основания продолжают проверяться.
Это отдельное согласование Domain/Application, не незаметное расширение guard.

## Доказательства и состояние PR

[Полные сравнения и семь контролей](design-readiness-scope-2026-12-03/results.json),
[исполнимый probe и исходный synthetic документ](design-readiness-scope-2026-12-03/probe.zip).
В архиве описана команда воспроизведения; output содержит source hashes,
scope/role/requirement/rule facts, цитаты и точные diagnostics.

26 существующих readiness tests повторно прошли. Probe прошёл Ruff и strict
Mypy; все девять архивных сравнений и семь контролей выполнены без inference.
Новых application tests, которые закрепляли бы широкую блокировку как желаемый
контракт, не добавлено. Старые archive/annotations/baseline не изменены.

[CI точного проверенного 2912bfe](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/47150458289)
завершился **success, все 9 jobs**, включая verify. Это инженерные проверки;
они не устраняют описанный scope blocker.

PR base остаётся `codex/architecture-design-6a`
(`37094473c11a7ccaf36c320fdd8fc22de9850224`), main —
`1d4324ba985ef5635cf33f0d1018357bbc6b6c80`. Ранее выполнен только изолированный
test merge с разрешением CHANGELOG и fake-llm Dockerfile; live PR не retargeted
и не merged. Этот follow-up публикует только evidence/docs и merge blocker.
