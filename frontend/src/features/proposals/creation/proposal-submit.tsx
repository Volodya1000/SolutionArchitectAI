import type { ProposalContext } from './proposal-draft';
import {
  type ProposalChoices,
  type ProposalView,
  type StartProposal,
} from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';
import { useProposalCommand } from '../hooks/use-proposal-command';
import { proposalEvidenceKey, type ProposalDraft } from './proposal-draft';
export function ProposalSubmit({
  choices,
  draft,
  parent,
  command,
  refreshing,
  context,
  sourceSketchId,
}: {
  choices: ProposalChoices;
  draft: ProposalDraft;
  parent: ProposalView | undefined;
  command: ReturnType<typeof useProposalCommand>;
  refreshing: boolean;
  context: ProposalContext | undefined;
  sourceSketchId: string | undefined;
}) {
  const selected = choices.requirements.find((item) => item.id === draft.requirementId);
  const view = choices.views.find((item) => item.id === draft.viewId);
  const validText = Boolean(draft.request.trim() && (!parent || draft.feedback.trim()));
  const canSubmit =
    selected &&
    selected.blockers.length === 0 &&
    view &&
    draft.confirmed === proposalEvidenceKey(choices, draft) &&
    validText &&
    proposalContextCurrent(context, choices);
  const submit = () => {
    if (!selected) return;
    command.mutation.mutate({
      operation_id: crypto.randomUUID(),
      request_text: draft.request.trim(),
      expected_version: choices.base_version,
      expected_digest: choices.base_digest,
      expected_base_head: choices.base_head,
      expected_observed_head: choices.observed_head,
      requirement_id: selected.id,
      requirement_revision: selected.revision,
      view_id: draft.viewId,
      confirm_evidence: true,
      parent_proposal_id: parent?.proposal_id ?? null,
      feedback: parent ? draft.feedback.trim() : null,
      ...proposalTarget(context, parent),
      source_sketch_id: proposalSketchSource(sourceSketchId, parent, draft.includeParentSketch),
    });
  };
  return (
    <>
      <ProposalContextNotice context={context} choices={choices} />
      <Button disabled={!canSubmit || refreshing} onClick={submit}>
        {parent ? 'Получить исправленное предложение' : 'Получить предложение'}
      </Button>
    </>
  );
}

function proposalContextCurrent(
  context: ProposalContext | undefined,
  choices: ProposalChoices,
): boolean {
  if (!context?.check) return true;
  if (context.check.source.kind !== 'draft') return false;
  return (
    context.check.source.version === choices.base_version &&
    context.check.source.digest === choices.base_digest &&
    requirementContextCurrent(context, choices) &&
    choices.views.some((view) => view.id === context.viewId)
  );
}

function requirementContextCurrent(context: ProposalContext, choices: ProposalChoices): boolean {
  const requirement = context.check?.requirement;
  return Boolean(
    requirement &&
    choices.requirements.some(
      (item) => item.id === requirement.id && item.revision === requirement.revision,
    ),
  );
}

function ProposalContextNotice({
  context,
  choices,
}: {
  context: ProposalContext | undefined;
  choices: ProposalChoices;
}) {
  if (context?.check)
    return proposalContextCurrent(context, choices) ? (
      <p className="notice">
        Основание закреплено за проверкой: требование, вид и точная редакция модели.
      </p>
    ) : (
      <p className="notice error-text" role="alert">
        Основание этой проверки не совпадает с текущим черновиком. Подготовка исправления
        остановлена. Откройте текущую редакцию и повторите проверки.
      </p>
    );
  return (
    <ProposalBaseNotice
      selectedVersion={context?.version}
      baseVersion={choices.base_version}
      contextual={Boolean(context)}
    />
  );
}

function proposalTarget(
  context: ProposalContext | undefined,
  parent: ProposalView | undefined,
): Pick<StartProposal, 'design_scope' | 'data_subject_id' | 'interaction_subject_id'> {
  if (!context) return parentProposalTarget(parent);
  return {
    design_scope: context.designScope,
    data_subject_id: context.designScope === 'data_flows' ? (context.targetId ?? null) : null,
    interaction_subject_id:
      context.designScope === 'interactions' ? (context.targetId ?? null) : null,
  };
}

function parentProposalTarget(parent: ProposalView | undefined) {
  return {
    design_scope: parent?.design_scope ?? 'component_responsibility',
    data_subject_id: parent?.data_subject_id ?? null,
    interaction_subject_id: parent?.interaction_subject_id ?? null,
  } as const;
}

function ProposalBaseNotice({
  selectedVersion,
  baseVersion,
  contextual,
}: {
  selectedVersion: number | undefined;
  baseVersion: number;
  contextual: boolean;
}) {
  if (!contextual || selectedVersion === baseVersion) return null;
  return (
    <p className="notice">
      Вы просматриваете другую редакцию. Предложение будет подготовлено к текущему черновику №
      {baseVersion}; проверьте актуальное основание перед отправкой.
    </p>
  );
}

function proposalSketchSource(
  selected: string | undefined,
  parent: ProposalView | undefined,
  includeParent: boolean,
): string | null | undefined {
  if (selected) return selected;
  if (!parent?.source_sketch_id) return undefined;
  return includeParent ? parent.source_sketch_id : null;
}
