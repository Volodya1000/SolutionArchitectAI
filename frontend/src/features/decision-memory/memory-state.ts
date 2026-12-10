import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useParams, useSearchParams } from 'react-router';
import { readDecision, readDecisionMemory } from '../../shared/api/decision-memory';
import { repositoryHistory } from '../../shared/api/repository';
import { useTaskScope } from '../../shared/api/task-context';
import { memoryChat, memoryVersion } from './memory-address';

export function useMemoryState() {
  const scope = useTaskScope();
  const client = useQueryClient();
  const { decisionId } = useParams();
  const [search, setSearch] = useSearchParams();
  const version = memoryVersion(search.get('version'));
  const invalidVersion = search.has('version') && version === undefined;
  const history = useQuery({
    queryKey: [...scope.key, 'repository-history'],
    queryFn: () => repositoryHistory(scope.taskId),
    retry: false,
  });
  const index = useQuery({
    queryKey: [...scope.key, 'decision-memory', version],
    queryFn: () => readDecisionMemory(scope.taskId, version),
    enabled: !invalidVersion && !decisionId,
    retry: false,
    refetchOnMount: 'always',
  });
  const detail = useQuery({
    queryKey: [...scope.key, 'decision', decisionId, version],
    queryFn: () => readDecision(scope.taskId, decisionId!, version),
    enabled: !invalidVersion && Boolean(decisionId),
    retry: false,
    refetchOnMount: 'always',
  });
  const activeQuery = decisionId ? detail : index;
  const latestPending = version === undefined && activeQuery.isFetching;
  const latestUnavailable =
    version === undefined && (!activeQuery.isSuccess || activeQuery.isFetching);
  const snapshot = latestUnavailable ? undefined : decisionId ? detail.data : index.data;
  useEffect(() => {
    if (search.has('version') || activeQuery.isFetching || !activeQuery.isSuccess || !snapshot)
      return;
    const queryKey = decisionId
      ? [...scope.key, 'decision', decisionId, snapshot.version]
      : [...scope.key, 'decision-memory', snapshot.version];
    client.setQueryData(queryKey, snapshot);
    const next = new URLSearchParams(search);
    next.set('version', String(snapshot.version));
    setSearch(next, { replace: true });
  }, [
    search,
    setSearch,
    snapshot,
    client,
    scope.key,
    decisionId,
    activeQuery.isFetching,
    activeQuery.isSuccess,
  ]);
  const selectVersion = (nextVersion: string) => {
    const next = new URLSearchParams(search);
    next.set('version', nextVersion);
    setSearch(next);
  };
  return {
    history,
    index,
    detail,
    snapshot,
    decisionId,
    version,
    invalidVersion,
    latestPending,
    chatId: memoryChat(search.get('chat')),
    selectVersion,
  };
}
