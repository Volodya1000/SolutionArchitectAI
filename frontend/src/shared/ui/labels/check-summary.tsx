import type { Journal } from '../../api/resources/checks';
import { summary, useChecks, priorityCheck } from '../../api/queries/checks';
import { TaskLink } from '../navigation/task-link';
import { displayText } from '../content/display-text';
import './checks.css';

export function CheckSummary({ base }: { base?: number }) {
  const query = useChecks();
  if (query.isError)
    return (
      <p>
        Сводка недоступна.{' '}
        <TaskLink className="text-link" to="/checks">
          Повторить проверку данных
        </TaskLink>
      </p>
    );
  if (!query.data?.version) return null;
  const journal = query.data;
  const risk = journal.risks.length > 0;
  const first = priorityCheck(journal);
  return (
    <section className="check-summary" aria-label="Сводка проверок">
      <div>
        <strong>
          Черновик №{journal.version} · {summary(journal)}
        </strong>
        {first?.outcome === 'violation' && <p>{violationDescription(first)}</p>}
        {base !== undefined && base !== journal.version && (
          <p>Предложение основано на другой редакции.</p>
        )}
        {risk && (
          <p>
            <strong>Открытые риски · {journal.risks.length}</strong> ·{' '}
            {journal.risks.map((r) => displayText(r)).join(' · ')}
          </p>
        )}
        <small>
          Срок готовности и время ответа проверяются отдельно. Замер относится к одному запросу.
        </small>
      </div>
      <TaskLink className="text-link" to={checkLink(journal, first)}>
        Открыть проверки
      </TaskLink>
    </section>
  );
}

function violationDescription(report: Journal['history'][number]) {
  return report.command.declaration.kind === 'deadline'
    ? report.flow + ' · ' + (report.actual ?? 'Срок не задан')
    : report.flow;
}

function checkLink(journal: Journal, entry: Journal['history'][number] | undefined) {
  const path = '/checks?version=' + journal.version;
  return entry ? path + '&record=' + entry.command.operation_id : path;
}
