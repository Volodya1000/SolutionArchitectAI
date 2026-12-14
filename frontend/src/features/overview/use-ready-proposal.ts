import { useQuery } from '@tanstack/react-query';
import { proposalIndexOptions } from '../../shared/api/queries/workspace-queries';
import { useTaskScope } from '../../shared/api/scope/task-context';
import type { TaskOverviewData } from '../../shared/api/resources/overview';
export function useReadyProposal(overview: TaskOverviewData) {
  const scope = useTaskScope();
  const model = overview.architecture;
  const reviewable =
    overview.next_action.kind === 'view_architecture' &&
    model?.selected_analysis_matches &&
    model.valid;
  const proposals = useQuery({
    ...proposalIndexOptions(scope.key, scope.taskId),
    enabled: !!reviewable,
  });
  return (
    reviewable &&
    proposals.isSuccess &&
    proposals.data.find(
      (item) => item.status === 'ready' && item.base_version === model.draft_version,
    )
  );
}
