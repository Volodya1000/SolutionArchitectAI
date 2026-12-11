import { useQuery } from '@tanstack/react-query';
import { readProposal, readProposalProgress } from '../../../shared/api/resources/proposals';
import { taskKeys } from '../../../shared/api/queries/query-keys';
import { scopeKey } from '../../../shared/api/scope/task-address';
import { useTaskScope } from '../../../shared/api/scope/task-context';

export const proposalProgressKey = (
  taskId: string,
  proposalId: string,
  key: readonly unknown[] = scopeKey,
) => taskKeys(key).proposalProgress(taskId, proposalId);

export function useProposalQueries(taskId: string, proposalId: string) {
  const { key: scopeKey } = useTaskScope();
  const progress = useQuery({
    queryKey: proposalProgressKey(taskId, proposalId, scopeKey),
    queryFn: ({ signal }) => readProposalProgress(taskId, proposalId, signal),
    retry: false,
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 750 : false),
  });
  const status = progress.isSuccess ? progress.data.status : undefined;
  // A progress transition requires a fresh read of the protected review.
  const review = useQuery({
    queryKey: [...taskKeys(scopeKey).proposal(taskId, proposalId), status],
    queryFn: ({ signal }) => readProposal(taskId, proposalId, signal),
    enabled: progress.isSuccess,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  const refresh = async () => {
    const next = await progress.refetch();
    if (next.isSuccess && next.data.status === status) await review.refetch();
  };
  return { progress, review, refresh };
}
