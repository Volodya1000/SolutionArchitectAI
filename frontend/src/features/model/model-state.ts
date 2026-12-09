import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import {
  diagramSources,
  diagramViews,
  readModelView,
  type DiagramSource,
} from '../../shared/api/diagrams';
import { useTaskScope } from '../../shared/api/task-context';
import { zDiagramSourceOutput } from '../../shared/api/generated/zod.gen';

function decodeSource(value: string | null): DiagramSource | undefined {
  if (!value) return undefined;
  try {
    const source = zDiagramSourceOutput.safeParse(JSON.parse(value));
    return source.success ? source.data : undefined;
  } catch {
    return undefined;
  }
}

export function useModelWorkspace() {
  const scope = useTaskScope();
  const [search, setSearch] = useSearchParams();
  const sources = useQuery({
    queryKey: [...scope.key, 'diagram-sources'],
    queryFn: () => diagramSources(scope.taskId),
    retry: false,
  });
  const pin = search.get('snapshot');
  const source = decodeSource(pin) ?? (pin ? undefined : sources.data?.[0]?.source);
  const views = useQuery({
    queryKey: [...scope.key, 'diagram-views', source],
    queryFn: () => diagramViews(scope.taskId, source!),
    enabled: source !== undefined,
    retry: false,
  });
  const viewId = search.get('view') ?? views.data?.views[0]?.id;
  const view = useQuery({
    queryKey: [...scope.key, 'model-view', source, viewId],
    queryFn: () => readModelView(scope.taskId, source!, viewId!),
    enabled: source !== undefined && viewId !== undefined,
    retry: false,
  });
  const select = (values: Record<string, string | undefined>) => {
    const next = new URLSearchParams(search);
    if (source) next.set('snapshot', JSON.stringify(source));
    Object.entries(values).forEach(([key, value]) => {
      if (value === undefined) next.delete(key);
      else next.set(key, value);
    });
    setSearch(next);
  };
  useEffect(() => {
    if (pin || !source) return;
    const next = new URLSearchParams(search);
    next.set('snapshot', JSON.stringify(source));
    setSearch(next, { replace: true });
  }, [pin, source, search, setSearch]);
  const changeView = (id: string, object?: string) => select({ view: id, object });
  return { sources, views, view, source, pin, viewId, search, select, changeView };
}
