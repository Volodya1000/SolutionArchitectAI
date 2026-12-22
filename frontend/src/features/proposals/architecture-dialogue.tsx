import { useChecks, correction } from '../../shared/api/queries/checks';
import { z } from 'zod';
import { sessionStore } from '../../shared/storage/session-storage';
import { useReturnPoint } from '../../shared/ui/navigation/use-return-point';
import { type UseQueryResult, useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { discussionLabel } from '../../shared/api/resources/design-discussion';
import { useCreateDiscussion } from './hooks/use-create-discussion';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { chatListOptions } from '../../shared/api/queries/workspace-queries';
import type { ModelView } from '../../shared/api/resources/diagrams';
import {
  proposalChoices,
  proposalError,
  type ProposalView,
  type ProposalChoices,
  type StartDialogue,
} from '../../shared/api/resources/proposals';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { useDialogueCommand } from './hooks/use-proposal-command';

type Focus = Pick<
  StartDialogue,
  'expected_digest' | 'expected_version' | 'subject_id' | 'projection' | 'view_id'
>;
type Target = { id: string; name: string };

function targets(view: ModelView, calls: boolean): Target[] {
  const names = new Map(view.objects.map(({ object: o }) => [o.id, o.name]));
  const links = view.projection.edges
    .filter((edge, i, edges) => edges.findIndex((e) => e.entity_id === edge.entity_id) === i)
    .filter((e) => e.kind === (calls ? 'interaction' : 'data_flow'));
  const objects = view.objects.map(({ object: o }) => ({
    id: o.id,
    name: o.name + (o.owner_id ? ' · ' + (names.get(o.owner_id) ?? '') : '') + ' · №' + o.revision,
  }));
  return [
    ...links.map((e) => ({
      id: e.entity_id,
      name: e.name + ' · ' + names.get(e.source_id) + ' → ' + names.get(e.target_id),
    })),
    ...objects,
  ];
}

type DialogueProps = { view: ModelView; calls: boolean; selected: string | null };
export function ArchitectureDialogue({ view, calls, selected }: DialogueProps) {
  const [params] = useSearchParams();
  const details = useRef<HTMLDetailsElement>(null);
  const target = params.get('talk');
  const [open, setOpen] = useState(!!target);
  useEffect(() => {
    const panel = details.current;
    if (target && panel) {
      panel.open = true;
      panel.querySelector('summary')?.focus();
    }
  }, [target]);
  return (
    <details
      ref={details}
      className="architecture-dialogue"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Задать вопрос или изменить архитектуру</summary>
      {open && <DialogueSelection {...{ view, calls, selected }} />}
    </details>
  );
}

function useDiscussion(selected: string | null) {
  const [params, setParams] = useSearchParams();
  const scope = useTaskScope();

  const choose = (value: string) => {
    const next = new URLSearchParams(params);
    next.set('discussion', value);
    next.delete('proposal');
    setParams(next, { replace: true });
  };
  const chatId = params.get('discussion') ?? '';
  const target = pickTarget(params.get('talk'), selected);
  const create = useCreateDiscussion('Обсуждение архитектуры', choose, target);
  const chats = useQuery(chatListOptions(scope));
  const pick = (id: string) => {
    const next = new URLSearchParams(params);
    next.set('talk', id);
    next.delete('edge');
    next.delete('proposal');
    setParams(next, { replace: true });
  };
  return {
    target,
    chatId,
    choose,
    create,
    available: chats.data?.filter((c) => c.state === 'open') ?? [],
    failed: chats.isError || create.isError,
    pick,
  };
}

function pickTarget(chosen: string | null, selected: string | null) {
  return chosen ?? selected ?? '';
}
function DialogueSelection({ view, calls, selected }: DialogueProps) {
  const { target, chatId, choose, create, available, failed, pick } = useDiscussion(selected);
  const options = targets(view, calls);
  if (view.source.kind !== 'draft') return null;
  const subject = options.find((o) => o.id === target);
  return (
    <div className="proposal-form">
      <label>
        Предмет обсуждения
        <select value={subject?.id ?? ''} onChange={(event) => pick(event.target.value)}>
          <option value="">Выберите объект или связь</option>
          {options.map((item, index) => (
            <option key={item.id} value={item.id}>
              {index + 1}. {item.name}
            </option>
          ))}
        </select>
      </label>

      <label>
        Обсуждение проекта
        <select value={chatId} onChange={(event) => choose(event.target.value)}>
          <option value="">Выберите обсуждение</option>
          {available.map((c) => (
            <option key={c.id} value={c.id}>
              {discussionLabel(c, available)}
            </option>
          ))}
        </select>
      </label>
      <Button variant="outline" disabled={create.isPending} onClick={() => create.mutate()}>
        Создать обсуждение проекта
      </Button>
      {create.isSuccess && (
        <p role="status">Пока обсуждение пустое, повторное нажатие откроет его снова.</p>
      )}
      {failed && <p role="alert">Не удалось открыть обсуждение.</p>}
      {subject && available.some((c) => c.id === chatId) && (
        <DialogueRequest
          key={[
            chatId,
            target,
            view.source.version,
            view.source.digest,
            view.projection.view_id,
            calls,
          ].join(':')}
          chatId={chatId}
          focus={{
            projection: calls ? 'interactions' : 'data',
            expected_digest: view.source.digest,
            expected_version: view.source.version,
            view_id: view.projection.view_id,
            subject_id: target,
          }}
        />
      )}
    </div>
  );
}

function useCheckRequest(focus: Focus) {
  const [params] = useSearchParams();
  const id = params.get('check');
  const { data } = useChecks(Boolean(id));
  const entry = data?.history.find((r) => r.command.operation_id === id);
  if (!entry || !id || !data?.current_ids.includes(id) || entry.outcome !== 'violation') return '';
  const { declaration, draft } = entry.command;
  return declaration.flow_id === focus.subject_id &&
    draft.digest === focus.expected_digest &&
    draft.version === focus.expected_version
    ? correction(entry).slice(0, 1800)
    : '';
}
export function DialogueRequest({
  chatId,
  focus,
  parent,
}: {
  chatId: string;
  focus: Focus;
  parent?: ProposalView;
}) {
  const scope = useTaskScope();
  const draftKey = requestKey(scope.taskId, chatId, focus, parent);
  const { text, setText } = useRequestText(draftKey, focus, parent);
  const { ref, remember } = useReturnPoint<HTMLTextAreaElement>(draftKey);
  const [confirmed, confirm] = useState(false);
  const { mutation, pending } = useDialogueCommand(chatId, parent?.proposal_id, (sent) => {
    if (matchesSubject(sent, focus) && sessionStore.get(draftKey)?.trim() === sent.request_text)
      sessionStore.remove(draftKey);
  });
  const replay = replayFor(pending, focus);
  const choices = useQuery({
    queryKey: taskKeys(scope.key).proposalChoices('dialogue:' + chatId + focus.expected_digest),
    queryFn: () => proposalChoices(scope.taskId, chatId),
    retry: false,
  });
  const pins = choices.data;
  const current = isCurrent(pins, focus);
  const blocked = [!!pending, mutation.isPending, !text.trim(), !current, choices.isFetching].some(
    Boolean,
  );
  const send = (intent: StartDialogue['intent']) => {
    if (!pins?.analysis_digest || blocked) return;
    remember();
    mutation.mutate({
      ...focus,
      operation_id: crypto.randomUUID(),
      analysis_digest: pins.analysis_digest,
      expected_base_head: pins.base_head,
      expected_observed_head: pins.observed_head,
      design_scope: 'architecture_dialogue',
      intent,
      request_text: text.trim(),
      confirm_evidence: true,
      parent_proposal_id: parent?.proposal_id ?? null,
    });
  };
  return (
    <div className="proposal-form">
      {parent && <h4>Новый вариант с учётом замечания</h4>}
      <label>
        Вопрос или правка
        <textarea
          ref={ref}
          maxLength={1800}
          rows={4}
          value={replay?.request_text ?? text}
          disabled={!!pending}
          onChange={(event) => {
            sessionStore.set(draftKey, event.target.value);
            setText(event.target.value);
            confirm(false);
          }}
        />
      </label>
      <p>
        Черновик №{focus.expected_version} ·{' '}
        {focus.projection === 'data' ? 'Данные и потоки' : 'Системы и вызовы'}. Ответ и предложение
        сохранятся в обсуждении. Модель изменится только после принятия.
      </p>
      <BasisStatus choices={choices} current={current} />
      {!parent && <BackToProposal draftKey={draftKey} />}
      {parent?.status !== 'rejected' && (
        <Button disabled={blocked} variant="outline" onClick={() => send('explain')}>
          Объяснить без изменений
        </Button>
      )}
      <label className="proposal-confirm">
        <input type="checkbox" checked={confirmed} onChange={(e) => confirm(e.target.checked)} />
        Использовать принятый анализ для правки
      </label>
      <Button disabled={blocked || !confirmed} onClick={() => send('change')}>
        Подготовить правку
      </Button>
      <Submission {...{ mutation, pending, replay }} />
    </div>
  );
}

export function DialogueFollowup({ proposal: p }: { proposal: ProposalView }) {
  const subject = p.data_subject_id ?? p.interaction_subject_id;
  if (!subject || p.design_scope !== 'architecture_dialogue') return null;
  const projection = p.data_subject_id ? 'data' : 'interactions';
  const params = new URLSearchParams({
    snapshot: JSON.stringify({ kind: 'draft', version: p.base_version, digest: p.base_digest }),
    view: p.view_id,
    section: projection,
    talk: subject,
    discussion: p.chat_id,
    proposal: p.proposal_id,
  });
  return (
    <div className="dialogue-followup">
      <TaskLink to={'/model?' + params.toString()}>
        К предмету обсуждения · №{p.base_version}
      </TaskLink>
      {p.accepted_version && (
        <TaskLink to={'/model?draft=' + p.accepted_version + '&view=' + p.view_id}>
          Открыть обе схемы · №{p.accepted_version}
        </TaskLink>
      )}
      {(p.status === 'rejected' || p.status === 'needs_input') && (
        <DialogueRequest
          key={p.proposal_id + p.base_digest + p.review_digest}
          chatId={p.chat_id}
          parent={p}
          focus={{
            projection,
            view_id: p.view_id,
            subject_id: subject,
            expected_version: p.base_version,
            expected_digest: p.base_digest,
          }}
        />
      )}
    </div>
  );
}

function matchesSubject(command: StartDialogue, focus: Focus) {
  return (
    command.expected_digest === focus.expected_digest &&
    command.expected_version === focus.expected_version &&
    command.subject_id === focus.subject_id &&
    command.view_id === focus.view_id &&
    command.projection === focus.projection
  );
}
function isCurrent(pins: ProposalChoices | undefined, focus: Focus) {
  return (
    pins?.base_version === focus.expected_version &&
    pins.base_digest === focus.expected_digest &&
    !!pins.analysis_digest
  );
}
function BasisStatus({
  choices,
  current,
}: {
  choices: UseQueryResult<ProposalChoices>;
  current: boolean;
}) {
  const pins = choices.data;
  return (
    <>
      {choices.isPending && <p role="status">Проверяем основания…</p>}
      {choices.isError && <p role="alert">{proposalError(choices.error)}</p>}
      {pins && !current && (
        <p role="alert">
          Редакция устарела. <TaskLink to="/model">Открыть текущую модель</TaskLink>
        </p>
      )}
    </>
  );
}
function Submission({
  mutation,
  pending,
  replay,
}: Pick<ReturnType<typeof useDialogueCommand>, 'mutation' | 'pending'> & {
  replay: StartDialogue | null;
}) {
  return (
    <>
      {pending && !replay && (
        <p role="alert">
          Сначала проверьте исход запроса по другому предмету или редакции №
          {pending.expected_version}. Повтор отправит именно тот запрос.
        </p>
      )}
      {mutation.isPending && <p role="status">Закрепляем редакцию и запрос…</p>}
      {mutation.isError && <p role="alert">{proposalError(mutation.error)}</p>}
      {pending && !mutation.isPending && (
        <Button onClick={() => mutation.mutate(pending)}>Восстановить отправленный запрос</Button>
      )}
    </>
  );
}

function requestKey(taskId: string, chatId: string, focus: Focus, parent?: ProposalView) {
  return [
    'dialogue-text',
    taskId,
    chatId,
    focus.view_id,
    focus.projection,
    focus.subject_id,
    focus.expected_version,
    focus.expected_digest,
    parent?.proposal_id,
    parent?.review_digest,
  ].join(':');
}
function replayFor(pending: StartDialogue | null, focus: Focus) {
  return pending && matchesSubject(pending, focus) ? pending : null;
}
function BackToProposal({ draftKey }: { draftKey: string }) {
  const { ref, remember } = useReturnPoint<HTMLAnchorElement>('review-' + draftKey);
  const [search] = useSearchParams();
  const proposal = z.uuid().safeParse(search.get('proposal')).data;
  return proposal ? (
    <TaskLink
      ref={ref}
      onClick={remember}
      className="text-link"
      to={'/proposals/' + encodeURIComponent(proposal)}
    >
      Вернуться к предложению
    </TaskLink>
  ) : null;
}

function useRequestText(draftKey: string, focus: Focus, parent?: ProposalView) {
  const suggestion = useCheckRequest(focus);
  const [edited, setText] = useState(() => sessionStore.get(draftKey));
  const text = edited ?? parent?.request_text ?? suggestion;
  return { text, setText };
}
