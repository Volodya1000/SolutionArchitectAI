import { useQuery } from '@tanstack/react-query';
import { useState, type Dispatch, type SetStateAction } from 'react';
import { useTaskScope } from '../../shared/api/task-context';
import {
  proposalChoices,
  proposalError,
  startProposalSchema,
  type ProposalChoices,
  type ProposalView,
  type StartProposal,
} from '../../shared/api/proposals';
import { sessionStore } from '../../shared/ui/session-storage';
import { Button } from '../../shared/ui/button';
import { displayTitle } from '../../shared/ui/display-text';
import { readStoredCommand } from './pending-command';
import { useProposalCommand } from './use-proposal-command';
import { ProposalEvidence } from './proposal-evidence';
import type { DiscussionBinding } from '../../shared/api/discussions';
import type { SketchView } from '../../shared/api/sketches';

type ProposalContext = {
  subjectId: string;
  targetId?: string;
  request: string;
  viewId: string;
  version?: number;
  designScope: 'data_flows' | 'interactions';
};

export function ProposalPicker({
  taskId,
  chatId,
  discussion,
  disabled = false,
}: {
  taskId: string;
  chatId: string;
  discussion?: DiscussionBinding | null | undefined;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(() =>
    Boolean(readStoredCommand(`pending-proposal:${taskId}:${chatId}:new`, startProposalSchema)),
  );
  return (
    <div className="proposal-picker">
      <Button
        variant="outline"
        disabled={disabled}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        Предложить изменение
      </Button>
      {open && !disabled && (
        <ProposalForm
          taskId={taskId}
          chatId={chatId}
          context={discussionProposalContext(discussion)}
        />
      )}
    </div>
  );
}

export function ProposalForm({
  taskId,
  chatId,
  parent,
  context,
  sourceSketch,
}: {
  taskId: string;
  chatId: string;
  parent?: ProposalView;
  context?: ProposalContext | undefined;
  sourceSketch?: SketchView;
}) {
  const { key: scopeKey } = useTaskScope();
  const key = `${proposalDraftKey(taskId, chatId, parent, sourceSketch)}${contextDraftSuffix(context)}`;
  const sourceSketchId = sketchIdentity(sourceSketch);
  const [draft, setDraft] = useState(() => initialDraft(key, parent, context, sourceSketch));
  const command = useProposalCommand(taskId, chatId, parent?.proposal_id, sourceSketchId);
  const choices = useQuery({
    queryKey: [...scopeKey, 'proposal-choices', key],
    queryFn: () => proposalChoices(taskId, chatId),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const blocked = command.mutation.isPending || Boolean(command.pending);
  return (
    <div className="proposal-form">
      <fieldset disabled={blocked}>
        <legend>
          {parent ? 'Исправление отдельным предложением' : 'Основание и запрос изменения'}
        </legend>
        <ProposalRequest
          draft={draft}
          setDraft={setDraft}
          storageKey={key}
          revising={Boolean(parent)}
        />
        <ProposalSketchChoice parent={parent} draft={draft} setDraft={setDraft} storageKey={key} />
        {choices.isSuccess && (
          <ProposalChoiceFields
            choices={choices.data}
            draft={draft}
            setDraft={setDraft}
            taskId={taskId}
          />
        )}
        {choices.isSuccess && (
          <ProposalSubmit
            choices={choices.data}
            draft={draft}
            parent={parent}
            command={command}
            refreshing={choices.isFetching}
            context={context}
            sourceSketchId={sourceSketchId}
          />
        )}
      </fieldset>
      {choices.isPending && <p role="status">Загружаем основания…</p>}
      {choices.isError && <p role="alert">{proposalError(choices.error)}</p>}
      <Button
        variant="ghost"
        disabled={blocked || choices.isFetching}
        onClick={() => {
          setDraft({ ...draft, confirmed: null });
          void choices.refetch();
        }}
      >
        Обновить основания
      </Button>
      <ProposalCommandStatus command={command} taskId={taskId} />
    </div>
  );
}

function contextDraftSuffix(context: ProposalContext | undefined): string {
  if (!context) return '';
  return `:${context.subjectId}:${context.designScope === 'data_flows' ? 'data' : context.designScope}`;
}

function discussionProposalContext(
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

function sketchIdentity(sketch: SketchView | undefined): string | undefined {
  return sketch?.sketch_id;
}

type ProposalDraft = {
  request: string;
  feedback: string;
  requirementId: string;
  viewId: string;
  confirmed: string | null;
  includeParentSketch: boolean;
};
type DraftFields = { draft: ProposalDraft; setDraft: Dispatch<SetStateAction<ProposalDraft>> };

function proposalDraftKey(
  taskId: string,
  chatId: string,
  parent: ProposalView | undefined,
  sketch: SketchView | undefined,
) {
  return `proposal-draft:${taskId}:${chatId}:${parent?.proposal_id ?? sketch?.sketch_id ?? 'new'}`;
}

function initialDraft(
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

function ProposalSketchChoice({
  parent,
  draft,
  setDraft,
  storageKey,
}: DraftFields & { parent: ProposalView | undefined; storageKey: string }) {
  if (!parent?.source_sketch_id) return null;
  return (
    <div>
      <label className="proposal-confirm">
        <input
          type="checkbox"
          checked={draft.includeParentSketch}
          onChange={(event) => {
            setDraft({ ...draft, includeParentSketch: event.target.checked, confirmed: null });
            sessionStore.set(
              `${storageKey}:source-sketch`,
              event.target.checked ? 'include' : 'omit',
            );
          }}
        />
        Использовать исходный эскиз предложения
      </label>
      <p>Если база изменилась, можно подготовить исправление без прежнего эскиза.</p>
    </div>
  );
}

function ProposalRequest({
  draft,
  setDraft,
  storageKey,
  revising,
}: DraftFields & { storageKey: string; revising: boolean }) {
  return (
    <>
      <label>
        Запрос изменения
        <textarea
          value={draft.request}
          onChange={(event) => {
            setDraft({ ...draft, request: event.target.value });
            sessionStore.set(storageKey, event.target.value);
          }}
        />
      </label>
      {revising && (
        <label>
          Что исправить
          <textarea
            value={draft.feedback}
            onChange={(event) => {
              setDraft({ ...draft, feedback: event.target.value });
              sessionStore.set(`${storageKey}:feedback`, event.target.value);
            }}
          />
        </label>
      )}
    </>
  );
}

function ProposalChoiceFields({
  choices,
  draft,
  setDraft,
  taskId,
}: DraftFields & { choices: ProposalChoices; taskId: string }) {
  const selected = choices.requirements.find((item) => item.id === draft.requirementId);
  return (
    <>
      <p>База: черновик №{choices.base_version}</p>
      <ProposalSelection
        choices={choices}
        requirementId={draft.requirementId}
        viewId={draft.viewId}
        selectRequirement={(value) => setDraft({ ...draft, requirementId: value, confirmed: null })}
        selectView={(value) => setDraft({ ...draft, viewId: value, confirmed: null })}
      />
      {selected && (
        <ProposalEvidence requirement={selected} taskId={taskId} version={choices.base_version} />
      )}
      {selected && selected.blockers.length > 0 && (
        <div role="alert">
          <p>Сначала разрешите вопросы по выбранному требованию:</p>
          <ul>
            {selected.blockers.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        </div>
      )}
      <label className="proposal-confirm">
        <input
          type="checkbox"
          checked={draft.confirmed === proposalEvidenceKey(choices, draft)}
          disabled={!selected}
          onChange={(event) =>
            setDraft({
              ...draft,
              confirmed: event.target.checked ? proposalEvidenceKey(choices, draft) : null,
            })
          }
        />
        Использовать как основание для этого предложения
      </label>
    </>
  );
}

function ProposalSubmit({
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
    validText;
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
      <ProposalBaseNotice
        selectedVersion={context?.version}
        baseVersion={choices.base_version}
        contextual={Boolean(context)}
      />
      <Button disabled={!canSubmit || refreshing} onClick={submit}>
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

function proposalEvidenceKey(choices: ProposalChoices, draft: ProposalDraft): string {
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

function ProposalSelection({
  choices,
  requirementId,
  viewId,
  selectRequirement,
  selectView,
}: {
  choices: ProposalChoices;
  requirementId: string;
  viewId: string;
  selectRequirement: (id: string) => void;
  selectView: (id: string) => void;
}) {
  return (
    <>
      <label>
        Требование
        <select value={requirementId} onChange={(event) => selectRequirement(event.target.value)}>
          <option value="">Выберите требование</option>
          {choices.requirements.map((requirement) => (
            <option key={requirement.id} value={requirement.id}>
              {requirement.code &&
              !displayTitle(requirement.title).startsWith(`${requirement.code} · `)
                ? `${requirement.code} · `
                : ''}
              {displayTitle(requirement.title)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Логический вид
        <select value={viewId} onChange={(event) => selectView(event.target.value)}>
          <option value="">Выберите вид</option>
          {choices.views.map((view) => (
            <option key={view.id} value={view.id}>
              {view.name}
            </option>
          ))}
        </select>
      </label>
      {choices.requirements.length === 0 && (
        <p>Нет требований принятого анализа для предложения.</p>
      )}
      {choices.views.length === 0 && <p>В этой редакции нет именованных логических видов.</p>}
    </>
  );
}

function ProposalCommandStatus({
  command,
  taskId,
}: {
  command: ReturnType<typeof useProposalCommand>;
  taskId: string;
}) {
  return (
    <>
      {command.mutation.isError && <p role="alert">{proposalError(command.mutation.error)}</p>}
      {command.pending && !command.mutation.isPending && (
        <div className="notice">
          <p>
            Исход отправки не подтверждён. Сохранён исходный запрос: {command.pending.request_text}
          </p>
          <Button
            onClick={() => {
              if (command.pending) command.mutation.mutate(command.pending);
            }}
          >
            Проверить / повторить предложение
          </Button>
        </div>
      )}
      {command.mutation.isSuccess && (
        <p role="status">
          Предложение сохранено в истории чата.{' '}
          <a href={`/tasks/${taskId}/proposals/${command.mutation.data.proposal_id}`}>
            Открыть предложение
          </a>
        </p>
      )}
    </>
  );
}
