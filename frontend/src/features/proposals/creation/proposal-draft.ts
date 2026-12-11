import { diagramSourceKey, type DiagramSource } from '../../../shared/api/resources/diagrams';
import { type Dispatch, type SetStateAction } from 'react';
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
  designScope: 'component_responsibility' | 'data_flows' | 'interactions';
  check?: { source: DiagramSource; requirement: { id: string; revision: number } };
};

export type ProposalDraft = {
  request: string;
  feedback: string;
  requirementId: string;
  viewId: string;
  confirmed: string | null;
  includeParentSketch: boolean;
};

export type DraftFields = {
  draft: ProposalDraft;
  setDraft: Dispatch<SetStateAction<ProposalDraft>>;
};

export function discussionProposalContext(
  subject: DiscussionBinding | null | undefined,
): ProposalContext | undefined {
  if (!subject) return undefined;
  if (subject.kind === 'architecture_check') return checkProposalContext(subject);
  return subject.kind === 'model_data' ? dataProposalContext(subject) : undefined;
}

function dataProposalContext(subject: DiscussionBinding): ProposalContext | undefined {
  if (!subject.model_source || !subject.model_subject_id || !subject.model_view_id)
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

function checkProposalContext(subject: DiscussionBinding): ProposalContext | undefined {
  if (!subject.architecture_check) return undefined;
  const check = subject.architecture_check.check;
  const context = check.fix_context;
  if (!validCheckContext(subject)) return undefined;
  if (!context.requirement || !context.view_id || !context.design_scope) return undefined;
  return {
    subjectId: check.id,
    ...(context.subject_id ? { targetId: context.subject_id } : {}),
    check: { source: context.source, requirement: context.requirement },
    viewId: context.view_id,
    designScope: context.design_scope,
    ...(context.source.kind === 'draft' ? { version: context.source.version } : {}),
    request: `Предложи исправление формального замечания «${displayTitle(check.title)}». ${check.details} Основание: ${check.basis} Покажи альтернативу и точное сравнение. Сохрани остальные принятые свойства.`,
  };
}

function validCheckContext(subject: DiscussionBinding): boolean {
  const binding = subject.architecture_check;
  if (!binding?.check.fix_context.eligible) return false;
  const source = diagramSourceKey(binding.source);
  return (
    source === diagramSourceKey(binding.check.evaluated_source) &&
    source === diagramSourceKey(binding.check.fix_context.source)
  );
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
  context: ProposalContext | undefined,
  sketch: SketchView | undefined,
): ProposalDraft {
  return {
    request: initialRequest(key, parent, context, sketch),
    feedback: sessionStore.get(`${key}:feedback`) ?? '',
    requirementId: context?.check?.requirement.id ?? '',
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
  ]);
}

export function contextDraftSuffix(context: ProposalContext | undefined): string {
  if (!context) return '';
  return `:${context.subjectId}:${context.designScope === 'data_flows' ? 'data' : context.designScope}`;
}

export function discussionProposalRestriction(
  subject: DiscussionBinding | null | undefined,
): string | null {
  if (subject?.kind !== 'architecture_check') return null;
  return discussionProposalContext(subject)?.check
    ? null
    : (subject.architecture_check?.check.fix_context.blocked_reason ??
        'Подготовка исправления по этой проверке недоступна. Откройте текущую редакцию и актуальный отчёт.');
}
