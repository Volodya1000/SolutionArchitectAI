import type { RefinementBasis } from '../../../shared/api/resources/brd-addendums';
import { ReadableContent, OriginalText } from '../../../shared/ui/content/readable-content';
import { TaskLink } from '../../../shared/ui/navigation/task-link';

export function RefinementEvidence({ basis }: { basis: RefinementBasis[] }) {
  return (
    <ul className="addendum-evidence">
      {basis.map(({ refinement }) => (
        <li key={refinement.id}>
          <TaskLink
            className="text-link"
            to={`/requirements?run=${refinement.basis.analysis.run_id}&requirement=${refinement.basis.requirement_id}`}
          >
            Согласованная редакция требования · {refinement.revision}
          </TaskLink>
          <ReadableContent text={refinement.content.text} />
          <p>
            {refinement.author} · {new Date(refinement.created_at).toLocaleString('ru-RU')}
          </p>
          <p>Область: {refinement.content.scope}</p>
          <p>Условия: {refinement.content.conditions}</p>
          <p>Открыто: {refinement.content.open_remainder}</p>
          {refinement.basis.sources.map((source) => (
            <OriginalText
              key={`${source.version_id}:${source.fragment_id}`}
              text={source.quote}
              label="Исходная цитата BRD"
            />
          ))}
        </li>
      ))}
    </ul>
  );
}
