import type { ModelData } from '../../shared/api/resources/model-data';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { displayText } from '../../shared/ui/content/display-text';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { isTechnicalBasis } from './data-context';

export function ModelEvidence({
  data,
  row,
}: {
  data: Pick<ModelData, 'sources'>;
  row: Pick<ModelData['flows'][number], 'provenance'>;
}) {
  const scope = useTaskScope();
  const sources = data.sources.filter((source) => row.provenance.source_ids.includes(source.id));
  return (
    <section className="data-evidence" aria-label="Основание данных">
      <h3>Основание</h3>
      {row.provenance.fragment && <ReadableContent text={row.provenance.fragment} />}
      {row.provenance.basis
        ?.filter((basis) => !isTechnicalBasis(basis))
        .map((basis, index) => (
          <ReadableContent key={index} text={basis} />
        ))}
      {sources.map((source) => (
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
      ))}
      {sources.length === 0 && (
        <p className="data-muted">
          Источник прямо не связан с этим объектом. Основание изменения нужно проверить в
          предложении.
        </p>
      )}
    </section>
  );
}
