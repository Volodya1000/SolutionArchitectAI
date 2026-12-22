import { QueryError } from '../../shared/ui/feedback/query-error';
import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useRefinementApi } from '../../shared/api/resources/requirement-refinements';
import { ReadableContent } from '../../shared/ui/content/readable-content';

export function EffectiveRequirement({
  runId,
  requirementId,
}: {
  runId: string;
  requirementId: string;
}) {
  const scope = useTaskScope();
  const api = useRefinementApi();
  const query = useQuery({
    queryKey: [...scope.key, 'effective-requirements', runId],
    queryFn: () => api.list(runId),
    retry: false,
    refetchInterval: 5000,
  });
  if (query.isError)
    return (
      <QueryError
        error={query.error}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  const refinement = query.data?.find((item) => item.basis.requirement_id === requirementId);
  if (!refinement) return null;
  return (
    <section aria-label="Согласованная редакция">
      <strong>Согласованная редакция · {refinement.revision}</strong>
      <ReadableContent text={refinement.content.text} />
      <p>
        {refinement.author} · {new Date(refinement.created_at).toLocaleString('ru-RU')}
      </p>
      <p>Остаётся открытым: {refinement.content.open_remainder}</p>
      <small>Формулировка до уточнения</small>
    </section>
  );
}
