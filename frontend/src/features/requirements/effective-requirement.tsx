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
    queryKey: [...scope.key, 'effective-requirement', runId, requirementId],
    queryFn: () => api.latest(runId, requirementId),
    retry: false,
    refetchInterval: 5000,
  });
  if (!query.data) return null;
  return (
    <section aria-label="Согласованная редакция">
      <strong>Согласованная редакция · {query.data.revision}</strong>
      <ReadableContent text={query.data.content.text} />
      <p>
        {query.data.author} · {new Date(query.data.created_at).toLocaleString('ru-RU')}
      </p>
      <p>Остаётся открытым: {query.data.content.open_remainder}</p>
    </section>
  );
}
