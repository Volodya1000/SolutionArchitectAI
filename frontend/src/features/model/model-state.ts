import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import {
  diagramSources,
  diagramViews,
  readModelView,
  type DiagramSource,
} from '../../shared/api/diagrams';
import type { DiagramChoice } from '../../shared/api/generated/types.gen';
import { useTaskScope } from '../../shared/api/task-context';
import { zDiagramSourceOutput } from '../../shared/api/generated/zod.gen';
import { readModelData } from '../../shared/api/model-data';
import { readModelInteractions } from '../../shared/api/model-interactions';

function decodeSource(value: string | null): DiagramSource | undefined {
  if (!value) return undefined;
  try {
    const source = zDiagramSourceOutput.safeParse(JSON.parse(value));
    return source.success ? source.data : undefined;
  } catch {
    return undefined;
  }
}

function selectedSource(
  pin: string | null,
  draft: string | null,
  choices: DiagramChoice[],
): DiagramSource | undefined {
  if (pin !== null) return decodeSource(pin);
  if (draft !== null)
    return choices.find(
      (choice) => choice.source.kind === 'draft' && String(choice.source.version) === draft,
    )?.source;
  return choices[0]?.source;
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
  const draft = search.get('draft');
  const requested = pin !== null || draft !== null;
  const source = selectedSource(pin, draft, sources.data ?? []);
  const views = useQuery({
    queryKey: [...scope.key, 'diagram-views', source],
    queryFn: () => diagramViews(scope.taskId, source!),
    enabled: source !== undefined,
    retry: false,
  });
  const data = useQuery({
    queryKey: [...scope.key, 'model-data', source],
    queryFn: () => readModelData(scope.taskId, source!),
    enabled: source !== undefined,
    retry: false,
  });
  const interactions = useQuery({
    queryKey: [...scope.key, 'model-interactions', source],
    queryFn: () => readModelInteractions(scope.taskId, source!),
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
    next.delete('draft');
    if (source) next.set('snapshot', JSON.stringify(source));
    Object.entries(values).forEach(([key, value]) => {
      if (value === undefined) next.delete(key);
      else next.set(key, value);
    });
    setSearch(next);
  };
  useEffect(() => {
    if (pin !== null || !source || sources.isFetching) return;
    const next = new URLSearchParams(search);
    next.delete('draft');
    next.set('snapshot', JSON.stringify(source));
    setSearch(next, { replace: true });
  }, [pin, source, search, setSearch, sources.isFetching]);
  const changeView = (id: string, object?: string) =>
    select({
      view: id,
      object,
      data: undefined,
      relation: undefined,
      edge: undefined,
      catalog: undefined,
      section: undefined,
      interaction: undefined,
      interface: undefined,
      system: undefined,
    });
  return {
    sources,
    views,
    view,
    data,
    interactions,
    source,
    pin,
    requested,
    viewId,
    search,
    select,
    changeView,
  };
}
