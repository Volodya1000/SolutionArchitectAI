import type { Journal } from '../../api/resources/checks';
import { summary, useChecks, latestChecks } from '../../api/queries/checks';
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
  const first = latestChecks(journal).find((r) => r.outcome === 'violation');
  return (
    <section className="check-summary" aria-label="Сводка проверок">
      <div>
        <strong>
          Черновик №{journal.version} · {summary(journal)}
        </strong>
        {first && (
          <p>
            {first.flow} · {first.actual ?? 'Срок не задан'}
          </p>
        )}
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
          Сверьте срок в модели с требованием к потоку данных. Фактическое время работы измеряют
          отдельно.
        </small>
      </div>
      <TaskLink className="text-link" to={checkLink(journal)}>
        Открыть проверки
      </TaskLink>
    </section>
  );
}

function checkLink(journal: Journal) {
  const records = latestChecks(journal);
  const entry = records.find((r) => r.outcome === 'violation') ?? records[0];
  const path = '/checks?version=' + journal.version;
  return entry ? path + '&record=' + entry.command.operation_id : path;
}
