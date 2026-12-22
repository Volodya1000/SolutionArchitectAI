import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useSearchParams } from 'react-router';
import {
  diagramSourcesOptions,
  diagramViewsOptions,
} from '../../shared/api/queries/diagram-queries';
import {
  latestDiagramSource,
  readModelView,
  type DiagramSource,
} from '../../shared/api/resources/diagrams';
import type { DiagramChoice } from '../../shared/api/generated/types.gen';
import { zDiagramSourceOutput } from '../../shared/api/generated/zod.gen';
import { readModelData } from '../../shared/api/resources/model-data';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { readModelInteractions } from '../../shared/api/resources/model-interactions';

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
  return latestDiagramSource(choices);
}

export function useModelWorkspace() {
  const scope = useTaskScope();
  const [search, setSearch] = useSearchParams();
  const sources = useQuery({
    ...diagramSourcesOptions(scope.key, scope.taskId),
    retry: false,
  });
  const pin = search.get('snapshot');
  const draft = search.get('draft');
  const requested = pin !== null || draft !== null;
  const source = selectedSource(pin, draft, sources.data ?? []);
  const views = useQuery({
    ...diagramViewsOptions(scope.key, scope.taskId, source),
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
  const projection = projectionKind(search.get('section'), viewId, data.data, interactions.data);
  const view = useQuery({
    queryKey: [...scope.key, 'model-view', source, viewId, projection],
    queryFn: () => readModelView(scope.taskId, source!, viewId!, projection),
    enabled:
      source !== undefined && viewId !== undefined && !data.isLoading && !interactions.isLoading,
    retry: false,
  });
  const select = (values: Record<string, string | undefined>) => {
    const next = new URLSearchParams(search);
    next.delete('draft');
    if ('section' in values || 'view' in values || 'edge' in values) {
      next.delete('talk');
      next.delete('proposal');
    }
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
    search: withSelectedLink(search, view.data),
    select,
    changeView,
  };
}

function projectionKind(
  section: string | null,
  viewId: string | undefined,
  data: Awaited<ReturnType<typeof readModelData>> | undefined,
  interactions: Awaited<ReturnType<typeof readModelInteractions>> | undefined,
) {
  const mixed =
    data?.diagram.views.some((item) => item.id === viewId) &&
    interactions?.diagram.views.some((item) => item.id === viewId);
  return mixed ? (section === 'interactions' ? 'interactions' : 'data') : undefined;
}

function withSelectedLink(
  search: URLSearchParams,
  view?: Awaited<ReturnType<typeof readModelView>>,
) {
  const subject = search.get('talk');
  if (!subject || !view?.projection.edges.some((edge) => edge.entity_id === subject)) return search;
  const next = new URLSearchParams(search);
  next.set('edge', subject);
  return next;
}
