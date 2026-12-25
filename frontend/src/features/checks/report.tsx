import { TaskLink } from '../../shared/ui/navigation/task-link';
import { Button } from '../../shared/ui/button';
import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { SourceGroupLabel } from '../../shared/ui/labels/source-group-label';
import { flowLabel, resultLabel } from '../../shared/api/queries/checks';
import type { Report } from '../../shared/api/resources/checks';
import type { CheckActions, Model } from './check-form';
import { TimeoutReport } from './timeout-report';

function ModelLinks({ entry, model, current }: { entry: Report; model: Model; current: boolean }) {
  const { declaration, draft, operation_id: id } = entry.command;
  const flow = declaration.flow_id;
  const view = model.views.find((v) => v.edges.some((e) => e.relationship_id === flow));
  if (!view) return <p>В этой редакции нет вида с выбранной связью.</p>;
  const query = new URLSearchParams({
    snapshot: JSON.stringify(draft),
    view: view.id,
    section: 'data',
    edge: flow,
    relation: flow,
  });
  const fix = new URLSearchParams({
    snapshot: JSON.stringify(draft),
    view: view.id,
    section: 'data',
    talk: flow,
    check: id,
  });
  return (
    <div className="check-actions">
      <TaskLink className="text-link" to={'/model?' + query.toString()}>
        Открыть поток · №{draft.version}
      </TaskLink>
      {current && entry.outcome === 'violation' && declaration.kind === 'deadline' && (
        <Button asChild>
          <TaskLink to={'/model?' + fix.toString()}>Предложить исправление</TaskLink>
        </Button>
      )}
    </div>
  );
}

export function ReportCard({
  entry,
  model,
  current,
  ...actions
}: CheckActions & {
  entry: Report;
  model: Model | null;
  current: boolean;
}) {
  const { declaration: rule, draft } = entry.command;
  const pin = entry.source;
  return (
    <article className="surface-card check-report" data-outcome={entry.outcome}>
      <div className="check-heading">
        <h2>{resultLabel(entry)}</h2>
        <strong>
          №{draft.version} · {current ? 'Актуально' : 'Устарело'}
        </strong>
      </div>
      {!current && (
        <p>Изменились редакция, документ, поток или условия вызова. Сохранён исходный результат.</p>
      )}
      <h3>{flowLabel(entry)}</h3>
      <Result key={entry.command.operation_id} entry={entry} current={current} {...actions} />
      <div>
        <h3>Требование · ред. {rule.revision}</h3>
        {!sameDisplayText(entry.requirement, pin.quote ?? '') && (
          <p>{displayText(entry.requirement)}</p>
        )}
      </div>
      <blockquote>{pin.quote}</blockquote>
      {pin.fragment_id && (
        <TaskLink
          className="text-link"
          target="_blank"
          rel="noreferrer"
          to={'/documents?version=' + pin.version_id + '&fragment=' + pin.fragment_id}
        >
          Открыть источник ·{' '}
          <SourceGroupLabel source={{ version_id: pin.version_id, fragment_id: pin.fragment_id }} />
        </TaskLink>
      )}
      {model && <ModelLinks entry={entry} current={current} model={model} />}
      <small>
        {entry.author} · {new Date(entry.created_at).toLocaleString('ru-RU')} · {entry.validator}
      </small>
      <details>
        <summary>Сведения о записи</summary>Запуск {entry.command.operation_id} · SHA-256 черновика{' '}
        {draft.digest} · SHA-256 документа {pin.sha256} · Зависимости {entry.dependency_digest}
      </details>
    </article>
  );
}

function Result({
  entry,
  current,
  ...actions
}: CheckActions & { entry: Report; current: boolean }) {
  const rule = entry.command.declaration;
  if (rule.kind === 'timeout') {
    return <TimeoutReport rule={rule} plan={entry.timeout_plan} current={current} {...actions} />;
  }
  return (
    <>
      {' '}
      {rule.kind === 'deadline' ? (
        <>
          <div className="check-facts">
            <div>
              Срок в проекте<strong>{entry.actual || 'Не задан'}</strong>
            </div>
            <div>
              Требуется не позднее
              <strong>
                {rule.limit} {rule.zone}
              </strong>
            </div>
          </div>
          {entry.outcome === 'violation' && (
            <p>
              Укажите срок готовности потока не позднее {rule.limit} {rule.zone} того же дня. Иначе
              проект допускает задержку.
            </p>
          )}
          {entry.outcome === 'not_run' && (
            <p>
              {entry.verified
                ? 'Не удалось сопоставить время или режим потока. Сверьте формат, день и пояс.'
                : 'Не удалось подтвердить источник.'}
            </p>
          )}
          {entry.outcome === 'not_applicable' && (
            <p>
              Режим потока {entry.access} не входит в выбранную область {rule.applies_to}.
            </p>
          )}
          <p>
            Проверяется только проектный срок. Старт, доступность данных и фактическая готовность к
            следующей операции не проверены.
          </p>
          {rule.excluded_conditions && (
            <p>Вне проверки по выбору пользователя · {rule.excluded_conditions}</p>
          )}
        </>
      ) : (
        <>
          <p>Проверенная часть · {rule.scope}</p>
          <p>Основание · {rule.reason}</p>
          <p>Остальные условия требования не подтверждены.</p>
        </>
      )}
    </>
  );
}
