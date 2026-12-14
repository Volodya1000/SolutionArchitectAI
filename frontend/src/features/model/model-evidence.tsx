import { useContext } from 'react';
import { useSearchParams } from 'react-router';
import { Button } from '../../shared/ui/button';
import { formatValue } from './model-format';
import { ModelFacts } from './model-facts';
import type { ModelData } from '../../shared/api/resources/model-data';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { displayText } from '../../shared/ui/content/display-text';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { isTechnicalBasis } from './data-context';

export function ModelPurpose({ row }: { row: Pick<ModelData['flows'][number], 'attributes'> }) {
  const purpose = row.attributes.find((a) => a.name === 'purpose');
  if (!purpose) return null;
  return (
    <dl className="data-properties">
      <dt>Назначение</dt>
      <dd>{formatValue(purpose.value)}</dd>
    </dl>
  );
}

export function ModelEvidence({
  data,
  row,
}: {
  data: Pick<ModelData, 'sources'>;
  row: Pick<ModelData['flows'][number], 'provenance' | 'id'>;
}) {
  const scope = useTaskScope();
  const view = useContext(ModelFacts);
  const requirements = view?.requirements.filter((r) =>
    row.provenance.requirement_refs?.some((ref) => ref.id === r.id && ref.revision === r.revision),
  );

  const sources = data.sources.filter((source) => row.provenance.source_ids.includes(source.id));
  return (
    <section className="data-evidence" aria-label="Основание данных">
      <DiscussSubject id={row.id} />
      <h3>Основание</h3>
      {view?.source.kind === 'draft' && <p>Черновик №{view.source.version}</p>}
      {requirements?.map((r) => (
        <p key={r.id}>
          Требование · ред. {r.revision} · {displayText(r.name)}
        </p>
      ))}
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

function DiscussSubject({ id }: { id: string }) {
  const view = useContext(ModelFacts);
  const [params, setParams] = useSearchParams();
  if (!view?.requirements.length || view.source.kind !== 'draft') return null;
  if (
    !view.objects.some((o) => o.object.id === id) &&
    !view.projection.edges.some((e) => e.entity_id === id)
  )
    return null;
  return (
    <Button
      variant="outline"
      onClick={() => {
        const next = new URLSearchParams(params);
        for (const key of ['object', 'data', 'relation', 'system', 'interaction', 'interface'])
          next.delete(key);
        next.set('talk', id);
        next.delete('proposal');
        setParams(next);
      }}
    >
      Обсудить этот элемент
    </Button>
  );
}
