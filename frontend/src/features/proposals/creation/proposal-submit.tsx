import type { ProposalContext } from './proposal-draft';
import {
  type ProposalChoices,
  type ProposalView,
  type StartProposal,
} from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';
import { useProposalCommand } from '../hooks/use-proposal-command';
import { proposalEvidenceKey, type ProposalDraft } from './proposal-draft';

function selectionHints(requirement: boolean, view: boolean): string[] {
  if (!requirement && !view) return ['Выберите требование и представление.'];
  if (!requirement) return ['Выберите требование.'];
  if (!view) return ['Выберите представление.'];
  return [];
}

function missingFields(choices: ProposalChoices, draft: ProposalDraft, revising: boolean) {
  const selected = choices.requirements.find((item) => item.id === draft.requirementId);
  const view = choices.views.some((item) => item.id === draft.viewId);
  const steps = selectionHints(Boolean(selected), view);
  if (selected?.blockers.length) steps.push('Ответьте на вопросы по требованию.');
  if (!draft.request.trim()) steps.push('Опишите нужное изменение.');
  if (revising && !draft.feedback.trim()) steps.push('Уточните, что исправить.');
  if (selected && draft.confirmed !== proposalEvidenceKey(choices, draft)) {
    steps.push('Подтвердите основание после проверки запроса.');
  }
  return steps;
}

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
  const missing = missingFields(choices, draft, !!parent);
  const submit = () => {
    if (!selected) return;
    command.mutation.mutate({
      operation_id: crypto.randomUUID(),
      ...(draft.discussion ? { discussion: draft.discussion } : {}),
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
      <ProposalBaseNotice
        selectedVersion={context?.version}
        baseVersion={choices.base_version}
        contextual={Boolean(context)}
      />
      {refreshing ? (
        <p className="notice">Проверьте актуальность основания и дождитесь обновления.</p>
      ) : (
        missing.length > 0 && <p className="notice">{missing.join(' ')}</p>
      )}
      <Button disabled={missing.length > 0 || refreshing} onClick={submit}>
        {parent ? 'Получить исправленное предложение' : 'Получить предложение'}
      </Button>
    </>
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
  if (!parent)
    return {
      design_scope: 'component_responsibility',
      data_subject_id: null,
      interaction_subject_id: null,
    } as const;
  if (
    parent.design_scope === 'initial_architecture' ||
    parent.design_scope === 'architecture_dialogue'
  )
    throw new Error('Для первого проекта доступен выбор состава');
  return {
    design_scope: parent.design_scope,
    data_subject_id: parent.data_subject_id ?? null,
    interaction_subject_id: parent.interaction_subject_id ?? null,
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
