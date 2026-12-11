import { queryOptions } from '@tanstack/react-query';
import { diagramSources, diagramViews, type DiagramSource } from '../resources/diagrams';
import { taskKeys } from './query-keys';

export const diagramSourcesOptions = (scope: readonly unknown[], taskId: string) =>
  queryOptions({
    queryKey: taskKeys(scope).diagramSources(taskId),
    queryFn: () => diagramSources(taskId),
    retry: false,
  });

export const diagramViewsOptions = (
  scope: readonly unknown[],
  taskId: string,
  source: DiagramSource | undefined,
) =>
  queryOptions({
    queryKey: taskKeys(scope).diagramViews(taskId, source),
    queryFn: () => {
      if (!source) throw new Error('Выберите редакцию модели.');
      return diagramViews(taskId, source);
    },
    enabled: source !== undefined,
    retry: false,
  });
