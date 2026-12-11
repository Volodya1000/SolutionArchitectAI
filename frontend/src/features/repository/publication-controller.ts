import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { publicationReview } from '../../shared/api/resources/publication-review';
import { publicationBlock } from '../../shared/api/resources/publications';
import type { RepositoryHistory } from '../../shared/api/resources/repository';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { sessionStore } from '../../shared/storage/session-storage';
import { usePublication } from './use-publication';

function publicationCandidate(history: RepositoryHistory, selected: number | null) {
  const version = selected ?? history.status.draft_version;
  const draft = history.drafts.find((entry) => entry.version === version);
  const head = history.status.observed_head;
  const block =
    version === null
      ? 'Сначала примите рабочую редакцию.'
      : publicationBlock(history.status, history.status.draft_version ?? 0);
  const published = version !== null && history.status.published_draft_version === version;
  const wrongBase = Boolean(!published && draft && draft.base_head !== head);
  return { version, draft, head, block, published, wrongBase };
}
function useDraftReview(
  history: RepositoryHistory,
  candidate: ReturnType<typeof publicationCandidate>,
  busy: boolean,
) {
  const scope = useTaskScope();
  const { version, head, draft, block } = candidate;
  return useQuery({
    queryKey: [...scope.key, 'publication-review', version, head, history.status.draft_version],
    queryFn: () => publicationReview(scope.taskId, version ?? 0, history),
    enabled: version !== null && Boolean(draft?.valid) && !block && !busy && !candidate.published,
    retry: false,
  });
}
function publicationDisabled(candidate: ReturnType<typeof publicationCandidate>, busy: boolean) {
  return (
    busy ||
    candidate.published ||
    Boolean(candidate.block) ||
    !candidate.draft?.valid ||
    candidate.wrongBase
  );
}
export function useRepositoryPublication(history: RepositoryHistory) {
  const scope = useTaskScope();
  const state = usePublication(scope.taskId, history.drafts);
  const [selected, select] = useState<number | null>(null);
  const candidate = publicationCandidate(history, selected);
  const { version, draft, head, block, published, wrongBase } = candidate;
  const reasonKey = `repository-reason:${scope.taskId}`;
  const [reason, setReason] = useState(() => sessionStore.get(reasonKey) ?? '');
  const [confirmation, confirm] = useState<string | null>(null);
  const busy = state.mutation.isPending || Boolean(state.pending);
  const review = useDraftReview(history, candidate, busy);
  const preview = review.isError ? undefined : review.data;
  const confirmed = Boolean(preview && confirmation === preview.reviewed_diff_digest);
  const unavailable = publicationDisabled(candidate, busy);
  const disabled = unavailable || review.isFetching || !preview || !confirmed || !reason.trim();
  const publish = () => {
    if (disabled || !head || !preview) return;
    state.mutation.mutate({
      recover: false,
      command: {
        operation_id: crypto.randomUUID(),
        draft_version: preview.draft_version,
        expected_head: head,
        reason: reason.trim(),
        selection: {
          expected_current_version: preview.current_draft_version,
          selected_draft_digest: preview.draft_digest,
          reviewed_diff_digest: preview.reviewed_diff_digest,
        },
      },
    });
  };
  const changeReason = (value: string) => {
    setReason(value);
    sessionStore.set(reasonKey, value);
  };
  const choose = (value: number) => {
    select(value);
    confirm(null);
  };
  return {
    state,
    version,
    draft,
    review,
    preview,
    published,
    block,
    wrongBase,
    busy,
    disabled,
    reason,
    changeReason,
    confirmed,
    confirm: (value: boolean) => confirm(value ? (preview?.reviewed_diff_digest ?? null) : null),
    choose,
    publish,
    expectedHead: head,
  };
}
