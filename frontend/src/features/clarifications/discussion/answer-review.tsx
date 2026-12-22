import { ApiError } from '../../../shared/api/errors/api-error';
import type { ClarificationView } from '../../../shared/api/resources/clarifications';
import { useState, useEffect, useRef } from 'react';
import { useQuery } from '@tanstack/react-query';
import { discussionOptions } from '../../../shared/api/queries/discussion-queries';
import {
  useClarifications,
  useInvalidateClarifications,
} from '../../../shared/api/queries/use-clarifications';
import { type DiscussionBinding } from '../../../shared/api/resources/discussions';
import {
  type Review,
  type ReviewCommand,
  type ReviewEvent,
  reviewCommand,
  useReviewApi,
} from '../../../shared/api/resources/answer-review';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { ReviewActions } from './review-actions';
import { AssumptionActions, AssumptionDetails } from './assumption-review';
import { useClarificationSync } from '../../../shared/api/queries/clarification-sync';
import { usePersistedCommand } from '../commands/use-persisted-command';

type Props = {
  userText?: string | undefined;
  chatId: string;
  lastMessage: string | undefined;
  closed: boolean;
  running: boolean;
};
type Variant = Extract<ReviewEvent, { kind: 'answer' | 'assumption' | 'verification' }>;
type Submit = (command: ReviewCommand) => void;

export function AnswerReviewCard(props: Props) {
  const scope = useTaskScope();
  const { data } = useQuery(discussionOptions(scope, props.chatId));
  return data?.question || data?.assumption ? (
    <ChatReview key={scope.key.join(':') + props.chatId} {...props} subject={data} />
  ) : null;
}

function ChatReview({
  subject,
  chatId,
  userText,
  lastMessage,
  closed,
  running,
}: Props & { subject: DiscussionBinding }) {
  useClarificationSync();
  const api = useReviewApi();
  const scope = useTaskScope();
  const invalidate = useInvalidateClarifications();
  const query = useQuery({
    queryKey: [...scope.key, 'answer-review', chatId, lastMessage, running],
    queryFn: () => api.read(chatId),
    retry: false,
    refetchOnWindowFocus: 'always',
    placeholderData: (previous) => previous,
  });
  const state = usePersistedCommand({
    key: 'review:' + chatId,
    schema: reviewCommand,
    recover: (id) => api.recover(chatId, id),
    execute: (command) => api.execute(chatId, command),
    onSuccess: invalidate,
    onConflict: invalidate,
  });
  const pending = state.pending;
  const disabled = [closed, running, state.mutation.isPending, state.recovery.isFetching].includes(
    true,
  );
  const review = query.data;
  const allowTransfer = canTransfer(review, disabled, Boolean(pending));
  const version = review?.events.length;
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (version) ref.current?.scrollIntoView({ block: 'nearest' });
  }, [version]);
  if (!lastMessage && !version) return null;
  return (
    <section className="surface-card answer-review" ref={ref} aria-label="Рассмотрение ответа">
      {query.isError && (
        <Button onClick={() => void query.refetch()}>Загрузить предложение повторно</Button>
      )}
      {review && (
        <ReviewBody
          chatId={chatId}
          subject={subject}
          review={review}
          ownOperation={state.mutation.variables?.operation_id}
          canEdit={!disabled && !pending && !query.isError}
          submit={state.submit}
          latest={lastMessage}
        />
      )}
      <ReviewStatus state={state} disabled={disabled} review={review} />
      {allowTransfer && (
        <TransferAnswer
          subject={subject}
          text={userText}
          latest={lastMessage}
          command={state.mutation.variables}
          error={state.mutation.error}
        />
      )}
    </section>
  );
}
function canTransfer(review: Review | undefined, disabled: boolean, pending: boolean) {
  return review?.current_basis && !disabled && !pending;
}
function supportFailure(error: unknown) {
  return error instanceof ApiError && error.code?.includes('_support_missing');
}
function TransferAnswer({
  subject,
  text,
  latest,
  command,
  error,
}: {
  subject: DiscussionBinding;
  text: string | undefined;
  latest: string | undefined;
  command: ReviewCommand | undefined;
  error: unknown;
}) {
  if (
    !subject.question ||
    !text ||
    text.length > 8000 ||
    !supportFailure(error) ||
    !command ||
    !('last_message_id' in command) ||
    command.last_message_id !== latest
  )
    return null;
  return (
    <TaskLink
      className="text-link"
      to={subject.backlink}
      state={{
        manualAnswer: {
          id: subject.question.question_id,
          run: subject.question.run_id,
          revision: subject.question.revision,
          text,
          assumption: command.action === 'prepare_assumption',
        },
      }}
    >
      Проверить свой текст в вопросе без запроса к модели
    </TaskLink>
  );
}

function ReviewBody({
  chatId,
  ownOperation,
  review,
  subject,
  canEdit,
  submit,
  latest,
}: {
  chatId: string;
  ownOperation: string | undefined;
  review: Review;
  subject: DiscussionBinding;
  canEdit: boolean;
  submit: Submit;
  latest: string | undefined;
}) {
  const last = review.events.at(-1);
  const [visible, setVisible] = useState(last?.operation_id);
  const selected = selectedEvent(review.events, visible, ownOperation);
  const remote = isRemoteProposal(last, selected?.operation_id);
  const shown = remote ? selected : last;
  const previous = review.events.slice(0, -1);
  return (
    <>
      {previous.length > 0 && (
        <details>
          <summary>История рассмотрения · {previous.length}</summary>
          {previous.map((event) => (
            <EventDetails key={event.operation_id} event={event} />
          ))}
        </details>
      )}
      {remote && (
        <div role="alert">
          <p>Появилась новая редакция. Ваш черновик сохранён и относится к прежнему предложению.</p>
          <Button onClick={() => setVisible(last.operation_id)}>Показать новую редакцию</Button>
        </div>
      )}
      {shown && (
        <>
          {shown.kind !== 'clarify' && <strong>{subject.title}</strong>}
          <EventDetails event={shown} />
        </>
      )}
      {review.events
        .filter(
          (event): event is Extract<ReviewEvent, { kind: 'answer' }> => event.kind === 'answer',
        )
        .map((proposal) => (
          <ReviewActions
            key={proposal.proposal_id}
            chatId={chatId}
            proposal={proposal}
            selected={shown?.kind === 'answer' && shown.proposal_id === proposal.proposal_id}
            current={
              last?.kind === 'answer' &&
              last.proposal_id === proposal.proposal_id &&
              review.current_basis &&
              latest === review.last_message_id &&
              latest === proposal.message_ids.at(-1)
            }
            canSubmit={canEdit}
            submit={submit}
          />
        ))}
      {review.events
        .filter(
          (event): event is Extract<ReviewEvent, { kind: 'assumption' | 'verification' }> =>
            event.kind === 'assumption' || event.kind === 'verification',
        )
        .map((proposal) => (
          <AssumptionActions
            key={proposal.proposal_id}
            chatId={chatId}
            proposal={proposal}
            selected={shown?.operation_id === proposal.operation_id}
            current={
              last?.operation_id === proposal.operation_id &&
              review.current_basis &&
              latest === proposal.message_ids.at(-1) &&
              latest === review.last_message_id
            }
            canSubmit={canEdit}
            submit={submit}
          />
        ))}
      {last?.kind === 'applied' ? (
        <Receipt event={last} backlink={subject.backlink} />
      ) : (
        <NextAction
          assumption={!!subject.assumption}
          review={review}
          latest={latest}
          canEdit={canEdit}
          submit={submit}
        />
      )}
    </>
  );
}

function selectedEvent(
  events: ReviewEvent[],
  visible: string | undefined,
  ownOperation: string | undefined,
) {
  const selected = events.find((event) => event.operation_id === visible);
  const own = events.find((event) => event.operation_id === ownOperation);
  return own && own.version > (selected?.version ?? 0) ? own : selected;
}

function isRemoteProposal(
  event: ReviewEvent | undefined,
  visible: string | undefined,
): event is Variant {
  return (
    (event?.kind === 'answer' || event?.kind === 'assumption' || event?.kind === 'verification') &&
    event.operation_id !== visible
  );
}

function EventDetails({ event }: { event: ReviewEvent }) {
  if (event.kind === 'assumption' || event.kind === 'verification')
    return <AssumptionDetails proposal={event} />;
  if (event.kind === 'clarify') return <p>Нужно уточнить · {event.question}</p>;
  if (event.kind === 'rejected')
    return (
      <p>
        Предложение отклонено · {event.author} · {event.reason}
      </p>
    );
  if (event.kind === 'applied') return <p className="review-text">{event.receipt.text}</p>;
  return (
    <div className="human-decision">
      <strong>Предложение ответа · редакция {event.version}</strong>
      <p className="notice">
        {event.origin === 'model' ? 'По переписке · ' + event.model : 'Правка · ' + event.author}
      </p>
      <p className="review-text">{event.answer.text}</p>
      <p className="review-text">Основание · {event.answer.basis}</p>
    </div>
  );
}

function Receipt({
  event,
  backlink,
}: {
  event: Extract<ReviewEvent, { kind: 'applied' }>;
  backlink: string;
}) {
  const receipt = event.receipt;
  const { data } = useClarifications(receipt.run_id);
  const question = data?.questions.find(
    (q) => q.id === receipt.question_id && q.revision === receipt.question_revision,
  );
  return (
    <div role="status">
      <ReceiptScope receipt={receipt} author={event.author} />
      <p>
        {new Date(event.created_at).toLocaleString('ru-RU')} · редакция вопроса{' '}
        {receipt.question_revision}
      </p>
      <p>Основание · {receipt.basis}</p>
      {question?.mandatory_conflict && (
        <p>
          {question.mandatory_conflict_resolved
            ? 'Обязательный конфликт разрешён'
            : 'Обязательный конфликт пока не разрешён'}
        </p>
      )}
      {data && (
        <p>
          Открытых вопросов · {data.questions.filter((q) => q.status === 'open').length}.{' '}
          {analysisNotice(data)}
        </p>
      )}
      <TaskLink className="text-link" to={backlink + '#decision-' + receipt.decision_id}>
        К сохранённому ответу
      </TaskLink>
    </div>
  );
}

function ReceiptScope({
  receipt,
  author,
}: {
  author: string;
  receipt: Extract<ReviewEvent, { kind: 'applied' }>['receipt'];
}) {
  return (
    <>
      {' '}
      <strong>
        {receipt.kind === 'assumption' ? 'Допущение сохранено' : 'Ответ сохранён'} · {author}
      </strong>
      <ReceiptResolution receipt={receipt} />
      {receipt.scope && <p>Область применимости · {receipt.scope}</p>}
      {receipt.residual_question_id && (
        <TaskLink to={`/questions?run=${receipt.run_id}&question=${receipt.residual_question_id}`}>
          Открытый остаток
        </TaskLink>
      )}
    </>
  );
}

function ReceiptResolution({
  receipt,
}: {
  receipt: Extract<ReviewEvent, { kind: 'applied' }>['receipt'];
}) {
  if (receipt.kind !== 'assumption') return null;
  const labels = {
    pending: 'Рабочее допущение, ожидает проверки',
    confirmed: 'Подтверждено результатом проверки',
    rejected: 'Опровергнуто результатом проверки',
  };
  return (
    <>
      <p>
        Статус в квитанции · {labels[receipt.resolution]} · редакция решения {receipt.revision}
      </p>
      {receipt.resolution_reason && <p>Основание проверки · {receipt.resolution_reason}</p>}
    </>
  );
}

function ReviewStatus({
  review,
  state,
  disabled,
}: {
  review: Review | undefined;
  state: ReturnType<typeof usePersistedCommand<ReviewCommand, ReviewEvent>>;
  disabled: boolean;
}) {
  const { pending } = state;
  if (review?.events.some((e) => e.operation_id === state.mutation.variables?.operation_id))
    return null;
  return (
    <>
      {' '}
      {state.mutation.isPending && (
        <p role="status">
          {['prepare', 'prepare_assumption'].includes(state.mutation.variables.action)
            ? 'Готовим предложение…'
            : 'Проверяем сохранение решения…'}
        </p>
      )}
      {pending && !disabled && (
        <>
          <p role="alert">Результат команды пока неизвестен.</p>
          <Button onClick={() => state.submit(pending)}>Проверить и повторить команду</Button>
        </>
      )}
      {state.mutation.isError && !pending && (
        <p role="alert">
          {!supportFailure(state.mutation.error) && 'Команда не выполнена. '}
          {state.mutation.error.message}
        </p>
      )}
    </>
  );
}
function NextAction({
  assumption,
  review,
  latest,
  canEdit,
  submit,
}: {
  assumption: boolean;
  review: Review;
  latest: string | undefined;
  canEdit: boolean;
  submit: Submit;
}) {
  if (!review.current_basis)
    return (
      <p role="alert">Основание изменилось. Откройте актуальный вопрос для нового обсуждения.</p>
    );
  if (!canEdit || !latest || latest !== review.last_message_id) return null;
  return <ReadyAction assumption={assumption} review={review} latest={latest} submit={submit} />;
}

function ReadyAction({
  assumption,
  review,
  latest,
  submit,
}: {
  assumption: boolean;
  review: Review;
  latest: string;
  submit: Submit;
}) {
  const last = review.events.at(-1);
  if (last?.kind === 'clarify' && last.message_ids.at(-1) === latest)
    return <p>Дополните ответ в переписке.</p>;
  if (isProposal(last) && last.message_ids.at(-1) === latest) return null;
  return (
    <>
      {last?.kind === 'answer' && <p>Есть новые реплики. Подготовьте ответ заново.</p>}
      {!assumption && (
        <Button
          onClick={() =>
            submit({
              operation_id: crypto.randomUUID(),
              action: 'prepare',
              expected_version: review.events.length,
              last_message_id: latest,
            })
          }
        >
          Подготовить ответ
        </Button>
      )}
      <AssumptionPrepareButtons
        assumption={assumption}
        review={review}
        latest={latest}
        submit={submit}
      />
    </>
  );
}

function AssumptionPrepareButtons({
  assumption,
  review,
  latest,
  submit,
}: {
  assumption: boolean;
  review: Review;
  latest: string;
  submit: Submit;
}) {
  return (
    <>
      {' '}
      {!assumption && (
        <details>
          <summary>Как подготовить допущение?</summary>
          <p>
            Напишите свою гипотезу, ответственного, срок и способ проверки, риск и меру защиты.
            Ассистент подготовит текст для проверки. Для сохранения потребуется ваше подтверждение.
          </p>
        </details>
      )}
      {(assumption
        ? ([
            ['replace', 'Подготовить пересмотр'],
            ['confirm', 'Рассмотреть подтверждение проверки'],
            ['refute', 'Рассмотреть опровержение'],
          ] as const)
        : ([['accept', 'Подготовить допущение']] as const)
      ).map(([purpose, label]) => (
        <Button
          key={purpose}
          variant="outline"
          onClick={() =>
            submit({
              operation_id: crypto.randomUUID(),
              action: 'prepare_assumption',
              purpose,
              expected_version: review.events.length,
              last_message_id: latest,
            })
          }
        >
          {label}
        </Button>
      ))}
    </>
  );
}

function analysisNotice(data: ClarificationView) {
  if (data.questions.some((q) => q.blocking && q.status === 'open'))
    return 'Анализ ожидает остальные обязательные ответы.';
  return data.resume_pending
    ? 'Продолжение анализа в очереди.'
    : 'Статус анализа проверяется отдельно.';
}

function isProposal(event: ReviewEvent | undefined): event is Variant {
  return event?.kind === 'answer' || event?.kind === 'assumption' || event?.kind === 'verification';
}
