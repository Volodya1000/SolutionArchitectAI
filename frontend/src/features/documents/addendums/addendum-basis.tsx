import type { AddendumBasis } from '../../../shared/api/resources/brd-addendums';
import { displayText, sameDisplayText, sourceLabel } from '../../../shared/ui/content/display-text';
import { OriginalText, ReadableContent } from '../../../shared/ui/content/readable-content';
import { TaskLink } from '../../../shared/ui/navigation/task-link';

export function AddendumEvidence({
  basis,
  versionId,
}: {
  basis: AddendumBasis[];
  versionId: string;
}) {
  return (
    <ul className="addendum-evidence">
      {basis.map(({ decision, question }) => (
        <li key={decision.decision_id}>
          <TaskLink
            className="text-link"
            to={`/questions?run=${decision.run_id}&question=${decision.question_id}&questions=all#decision-${decision.decision_id}`}
          >
            {decision.kind === 'assumption' ? 'Допущение' : 'Ответ'} · {displayText(question.text)}
          </TaskLink>
          <p>{displayText(decision.text)}</p>
          <small>
            {decision.author} · {new Date(decision.created_at).toLocaleString('ru-RU')} · редакция{' '}
            {decision.revision}
          </small>
          {question.sources
            .filter((source) => source.version_id === versionId)
            .map((source) => (
              <div key={source.fragment_id}>
                <TaskLink
                  className="text-link"
                  to={`/documents?version=${versionId}&fragment=${encodeURIComponent(source.fragment_id)}&run=${decision.run_id}`}
                >
                  {sourceLabel(source)}
                </TaskLink>
                {!sameDisplayText(source.quote, decision.text) && (
                  <ReadableContent text={source.quote} />
                )}
                <OriginalText text={source.quote} label="Оригинал цитаты" />
                {source.status === 'unverified' && (
                  <p className="notice evidence-warning">
                    Цитата требует проверки по оригиналу. {source.reason}
                  </p>
                )}
              </div>
            ))}
        </li>
      ))}
    </ul>
  );
}
