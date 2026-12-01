import { useQuery } from '@tanstack/react-query';
import { scopeKey } from '../../shared/api/client';
import { readProposal, readProposalProgress } from '../../shared/api/proposals';

export const proposalProgressKey = (taskId: string, proposalId: string) =>
  [...scopeKey, 'proposal-progress', taskId, proposalId] as const;

export function useProposalQueries(taskId: string, proposalId: string) {
  const progress = useQuery({
    queryKey: proposalProgressKey(taskId, proposalId),
    queryFn: ({ signal }) => readProposalProgress(taskId, proposalId, signal),
    retry: false,
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 750 : false),
  });
  const status = progress.isSuccess ? progress.data.status : undefined;
  // A progress transition requires a fresh read of the protected review.
  const review = useQuery({
    queryKey: [...scopeKey, 'proposal', taskId, proposalId, status],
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
