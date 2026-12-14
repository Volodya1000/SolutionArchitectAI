import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useLayoutEffect, useRef } from 'react';
import { matchRoutes, useLocation, useParams } from 'react-router';
import { chatSchema } from '../../shared/api/contracts/chat-contracts';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { defaultTaskId } from '../../shared/api/scope/task-address';
import { useTaskNavigate, useTaskScope } from '../../shared/api/scope/task-context';
import { readTaskBinding } from '../../shared/api/resources/tasks';
import { chatListOptions } from '../../shared/api/queries/workspace-queries';
import { useTaskSelection, type TaskSelection } from '../tasks/task-selection';
import { useWorkspaceContext } from './workspace-overview-cache';
import { workspaceSections } from './workspace-sections';
export function useWorkspaceData(settings: boolean) {
  const scope = useTaskScope();
  const { key: scopeKey, request } = scope;
  const { chatId } = useParams();
  const location = useLocation();
  const path = location.pathname.replace(/^\/tasks\/[^/]+/, '') || '/';
  const section = matchRoutes(workspaceSections, path)?.at(-1)?.route.handle.section ?? 'overview';
  const navigate = useTaskNavigate();
  const client = useQueryClient();
  const selection = useTaskSelection();
  const context = useWorkspaceContext();
  const titles = workspaceTitles(selection, context.projectName);
  const runId = context.runId;
  const binding = useQuery({
    queryKey: [...scopeKey, 'binding'],
    queryFn: () => readTaskBinding(scope.taskId),
    enabled: scope.explicit,
    retry: false,
  });
  useEffect(() => {
    if (
      !settings &&
      !scope.explicit &&
      location.pathname === '/' &&
      selection.ready &&
      selection.allTasks.length === 1 &&
      selection.allTasks[0]?.binding.task_id !== defaultTaskId
    ) {
      void navigate(`/tasks/${selection.allTasks[0]?.binding.task_id}`, { replace: true });
    }
  }, [settings, scope.explicit, location.pathname, selection.ready, selection.allTasks, navigate]);
  const chats = useQuery({
    ...chatListOptions(scope),
    enabled: section === 'chat' && (!scope.explicit || binding.isSuccess),
    refetchInterval: (query) =>
      !chatId && query.state.data?.some((chat) => ['pending', 'running'].includes(chat.title_state))
        ? 1000
        : false,
  });
  const generation = useRef(0);
  useLayoutEffect(
    () => () => {
      generation.current++;
    },
    [location, settings],
  );
  const create = useMutation({
    onMutate: () => generation.current,
    mutationFn: (title?: string) =>
      request('/chats', chatSchema, {
        method: 'POST',
        body: JSON.stringify(title ? { title } : {}),
      }),
    onSuccess: async (chat, _variables, started) => {
      await client.invalidateQueries({ queryKey: taskKeys(scopeKey).chats() });
      if (started === generation.current) await navigate(`/chats/${chat.id}`);
    },
  });
  useEffect(() => {
    if (section === 'chat' && !chatId) {
      void client.refetchQueries(
        { queryKey: taskKeys(scopeKey).chats() },
        { cancelRefetch: false },
      );
    }
  }, [client, section, chatId, scopeKey]);
  const selected = chats.data?.find((chat) => chat.id === chatId);
  return {
    scope,
    section,
    chatId,
    selection,
    ...titles,
    runId,
    binding,
    chats,
    create,
    selected,
    choose: needsSelection(
      scope.explicit,
      location.pathname,
      selection.ready,
      selection.current !== undefined,
    ),
  };
}

function needsSelection(explicit: boolean, path: string, ready: boolean, known: boolean) {
  return !explicit && path === '/' && ready && !known;
}

function workspaceTitles(
  selection: TaskSelection,
  fallback: ReturnType<typeof useWorkspaceContext>['projectName'],
) {
  return { projectName: selection.project?.title ?? fallback, taskTitle: selection.current?.title };
}
