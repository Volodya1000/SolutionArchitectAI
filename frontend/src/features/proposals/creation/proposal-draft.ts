import type { Selection, ModelBase } from '../discussion/discussion-draft';
import type { DiscussionBinding } from '../../../shared/api/resources/discussions';
import { type ProposalChoices, type ProposalView } from '../../../shared/api/resources/proposals';
import type { SketchView } from '../../../shared/api/resources/sketches';
import { sessionStore } from '../../../shared/storage/session-storage';
import { displayTitle } from '../../../shared/ui/content/display-text';
export type ProposalContext = {
  subjectId: string;
  targetId?: string;
  request: string;
  viewId: string;
  version?: number;
  designScope: 'data_flows' | 'interactions';
};

export type ProposalDraft = {
  discussion?: Selection;
  base?: ModelBase | undefined;
  request: string;
  feedback: string;
  requirementId: string;
  viewId: string;
  confirmed: string | null;
  includeParentSketch: boolean;
};

export type DraftFields = {
  draft: ProposalDraft;
  setDraft: (draft: ProposalDraft) => void;
};

export function discussionProposalContext(
  subject: DiscussionBinding | null | undefined,
): ProposalContext | undefined {
  if (
    subject?.kind !== 'model_data' ||
    !subject.model_source ||
    !subject.model_subject_id ||
    !subject.model_view_id
  )
    return undefined;
  return {
    subjectId: subject.model_subject_id,
    ...(subject.model_subject_id !== subject.model_view_id
      ? { targetId: subject.model_subject_id }
      : {}),
    request: `Предложи изменение ${subject.model_design_scope === 'interactions' ? 'взаимодействий' : 'данных и потоков'} для «${displayTitle(subject.title).replaceAll('_', ' ')}». Покажи основание, альтернативу и сравнение; сохрани остальные принятые свойства.`,
    viewId: subject.model_view_id,
    ...(subject.model_source.kind === 'draft' ? { version: subject.model_source.version } : {}),
    designScope: subject.model_design_scope ?? 'data_flows',
  };
}

export function proposalDraftKey(
  taskId: string,
  chatId: string,
  parent: ProposalView | undefined,
  sketch: SketchView | undefined,
) {
  return `proposal-draft:${taskId}:${chatId}:${parent?.proposal_id ?? sketch?.sketch_id ?? 'new'}`;
}

export function initialDraft(
  key: string,
  parent: ProposalView | undefined,
  context: { request: string; viewId: string } | undefined,
  sketch: SketchView | undefined,
): ProposalDraft {
  return {
    request: initialRequest(key, parent, context, sketch),
    feedback: sessionStore.get(`${key}:feedback`) ?? '',
    requirementId: '',
    viewId: context?.viewId ?? '',
    confirmed: null,
    includeParentSketch: sessionStore.get(`${key}:source-sketch`) !== 'omit',
  };
}

function initialRequest(
  key: string,
  parent: ProposalView | undefined,
  context: { request: string } | undefined,
  sketch: SketchView | undefined,
): string {
  return sessionStore.get(key) ?? parent?.request_text ?? context?.request ?? sketchRequest(sketch);
}

function sketchRequest(sketch: SketchView | undefined): string {
  if (!sketch) return '';
  return `Учесть эскиз «${sketch.graph.title}», вариант ${sketch.version}: ${sketch.instruction}`.slice(
    0,
    4000,
  );
}

export function proposalEvidenceKey(choices: ProposalChoices, draft: ProposalDraft): string {
  const requirement = choices.requirements.find((item) => item.id === draft.requirementId);
  return JSON.stringify([
    choices.base_version,
    choices.base_digest,
    choices.base_head,
    choices.observed_head,
    draft.requirementId,
    requirement?.revision,
    draft.viewId,
    draft.discussion,
  ]);
}

export function contextDraftSuffix(context: ProposalContext | undefined): string {
  if (!context) return '';
  return `:${context.subjectId}:${context.designScope === 'data_flows' ? 'data' : context.designScope}`;
}
