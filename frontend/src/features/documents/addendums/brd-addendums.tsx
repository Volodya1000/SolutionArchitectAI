import { RefinementEvidence } from './refinement-basis';
import { useQuery } from '@tanstack/react-query';
import { useBrdAddendumApi } from '../../../shared/api/resources/brd-addendums';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { OriginalText, ReadableContent } from '../../../shared/ui/content/readable-content';
import { AddendumEvidence } from './addendum-basis';
import { AddendumSelection } from './addendum-selection';

export function BrdAddendums({ versionId }: { versionId: string }) {
  const { key } = useTaskScope();
  const { addendumSources, listAddendums } = useBrdAddendumApi();
  const sources = useQuery({
    queryKey: [...key, 'addendum-sources', versionId],
    queryFn: () => addendumSources(versionId),
  });
  const saved = useQuery({
    queryKey: [...key, 'addendums', versionId],
    queryFn: () => listAddendums(versionId),
  });
  return (
    <section id="brd-addendums" className="brd-addendums" aria-label="Дополнения архитектора">
      <h2>Дополнения архитектора</h2>
      <p className="notice">
        Согласованные редакции требований, ответы и допущения для этой версии BRD.
      </p>
      {saved.isPending && <p role="status">Загружаем дополнения…</p>}
      {saved.isError && (
        <QueryError
          error={saved.error}
          retry={() => {
            void saved.refetch();
          }}
        />
      )}
      {saved.data?.map((addendum, index) => (
        <details key={addendum.id} className="saved-addendum" open>
          <summary>
            Дополнение {index + 1} · {addendum.author} ·{' '}
            {new Date(addendum.created_at).toLocaleString('ru-RU')}
          </summary>
          <ReadableContent className="addendum-text" text={addendum.text} />
          <OriginalText text={addendum.text} label="Оригинал дополнения" />
          <details>
            <summary>Редакции, решения и источники</summary>
            <AddendumEvidence basis={addendum.basis} versionId={versionId} />
            <RefinementEvidence basis={addendum.refinements ?? []} />
          </details>
          <details>
            <summary>Технические сведения дополнения</summary>
            <p className="version-meta">
              SHA-256 дополнения: {addendum.sha256}
              <br />
              BRD: {addendum.source_sha256}
            </p>
          </details>
        </details>
      ))}
      {sources.isError && (
        <QueryError
          error={sources.error}
          retry={() => {
            void sources.refetch();
          }}
        />
      )}
      {sources.isPending && <p role="status">Ищем сохранённые ответы…</p>}
      {sources.data && <AddendumSelection versionId={versionId} sources={sources.data} />}
    </section>
  );
}
