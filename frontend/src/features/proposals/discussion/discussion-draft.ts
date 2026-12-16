import { useQueries } from '@tanstack/react-query';
import { z } from 'zod';
import { zDiscussionSelectionInput } from '../../../shared/api/generated/zod.gen';
import { useBrdAddendumApi, type BrdAddendum } from '../../../shared/api/resources/brd-addendums';
import type { Refinement } from '../../../shared/api/resources/requirement-refinements';
import type {
  ProposalChoices,
  ProposalView,
  StartProposal,
} from '../../../shared/api/resources/proposals';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { readStoredCommand, saveStoredCommand } from '../../../shared/storage/stored-command';
import type { ProposalDraft } from '../creation/proposal-draft';

export type Selection = NonNullable<StartProposal['discussion']>;
const baseSchema = z.object({
  base_version: z.int(),
  base_digest: z.string(),
  base_head: z.string(),
  observed_head: z.string(),
});
const fields = z.object({
  discussion: zDiscussionSelectionInput,
  viewId: z.string(),
  base: baseSchema.optional(),
});
export type ModelBase = z.infer<typeof baseSchema>;

export function discussionDraft(key: string, refinement: Refinement, parent?: ProposalView) {
  const saved = readStoredCommand(key + ':basis', fields);
  if (parent?.discussion) {
    return {
      discussion: parent.discussion.selection,
      requirementId: refinement.basis.requirement_id,
      viewId: saved?.viewId ?? parent.view_id,
      base: baseSchema.parse(parent),
    };
  }
  return {
    discussion: saved?.discussion ?? initialSelection(refinement),
    requirementId: refinement.basis.requirement_id,
    viewId: saved?.viewId ?? '',
    base: saved?.base,
  };
}

export function storeDiscussion(key: string, draft: ProposalDraft, choices?: ProposalChoices) {
  if (!draft.discussion) return draft;
  const base = draft.base ?? (choices && baseSchema.parse(choices));
  saveStoredCommand(key + ':basis', { viewId: draft.viewId, discussion: draft.discussion, base });
  return { ...draft, base };
}

export function sameModel(base: ModelBase | undefined, choices: ProposalChoices) {
  return (
    !base ||
    (base.base_version === choices.base_version &&
      base.base_digest === choices.base_digest &&
      base.base_head === choices.base_head &&
      base.observed_head === choices.observed_head)
  );
}

export function useDiscussionAddenda(refinement: Refinement | undefined) {
  const { key } = useTaskScope();
  const api = useBrdAddendumApi();
  const versions = new Set(
    refinement?.basis.sources.flatMap((source) => (source.version_id ? [source.version_id] : [])),
  );
  const lists = useQueries({
    queries: [...versions].map((version) => ({
      queryKey: [...key, 'addendums', version],
      queryFn: () => api.listAddendums(version),
      retry: false,
    })),
  });
  return {
    options: lists
      .flatMap((list) => list.data ?? [])
      .filter((addendum) =>
        addendum.refinements?.some((item) => item.refinement.id === refinement?.id),
      ),
    failure: lists.find((list) => list.isError),
    loading: lists.some((list) => list.isPending),
  };
}

export function chosenAddendum(options: BrdAddendum[], selection?: Selection) {
  return options.find(
    (item) => item.id === selection?.addendum_id && item.sha256 === selection.addendum_sha256,
  );
}

export function availableDecisions(refinement: Refinement) {
  const { questions, decisions } = refinement.basis.analysis;
  return decisions.filter(
    (decision) =>
      decision.resolution !== 'rejected' &&
      questions.some(
        (question) =>
          question.id === decision.question_id && question.revision === decision.question_revision,
      ),
  );
}

function initialSelection(refinement: Refinement): Selection {
  const { basis } = refinement;
  return {
    refinement_id: refinement.id,
    run_id: basis.analysis.run_id,
    requirement_id: basis.requirement_id,
    revision: refinement.revision,
    decisions: availableDecisions(refinement).map(({ decision_id, revision }) => ({
      decision_id,
      revision,
    })),
    addendum_id: null,
    addendum_sha256: null,
  };
}
