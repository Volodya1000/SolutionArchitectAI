import type { CheckRow, CheckSubject } from '../../shared/api/resources/formal-checks';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { displayText } from '../../shared/ui/content/display-text';

export function CheckSubjects({
  subjects,
  showRevision = false,
}: {
  subjects: CheckSubject[];
  showRevision?: boolean;
}) {
  return (
    <div className="formal-subjects">
      {subjects.map((subject) =>
        subject.model_href ? (
          <TaskLink key={`${subject.kind}:${subject.id}`} to={subject.model_href}>
            {displayText(subject.name)}
            {showRevision && ` · редакция ${subject.revision}`}
          </TaskLink>
        ) : (
          <span key={`${subject.kind}:${subject.id}`}>
            {displayText(subject.name)}
            {showRevision && ` · редакция ${subject.revision}`}{' '}
            <small className="formal-muted">· Не включён в вид</small>
          </span>
        ),
      )}
    </div>
  );
}

export function CheckEvidence({ sources }: { sources: CheckRow['sources'] }) {
  const scope = useTaskScope();
  return (
    <section className="formal-evidence" aria-label="Источники проверки">
      <h3>Источники</h3>
      {sources.length === 0 ? (
        <p className="formal-muted">
          Источник не привязан к этой проверке. Отсутствующее основание не считается подтверждением.
        </p>
      ) : (
        sources.map((source) => (
          <div key={source.id}>
            {source.quote && (
              <blockquote>
                <ReadableContent text={source.quote} />
              </blockquote>
            )}
            {source.view_url && (
              <a href={scope.href(source.view_url)} target="_blank" rel="noreferrer">
                Открыть источник · {displayText(source.locator)}
              </a>
            )}
          </div>
        ))
      )}
    </section>
  );
}
