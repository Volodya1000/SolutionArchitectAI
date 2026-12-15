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
import { usePersistedCommand } from '../commands/use-persisted-command';

type Props = { chatId: string; lastMessage: string | undefined; closed: boolean; running: boolean };
type Variant = Extract<ReviewEvent, { kind: 'answer' }>;
type Submit = (command: ReviewCommand) => void;

export function AnswerReviewCard(props: Props) {
  const scope = useTaskScope();
  const { data } = useQuery(discussionOptions(scope, props.chatId));
  return data?.question ? <ChatReview {...props} subject={data} /> : null;
}

function ChatReview({
  subject,
  chatId,
  lastMessage,
  closed,
  running,
}: Props & { subject: DiscussionBinding }) {
  const api = useReviewApi();
  const scope = useTaskScope();
  const invalidate = useInvalidateClarifications();
  const query = useQuery({
    queryKey: [...scope.key, 'answer-review', chatId, lastMessage, running],
    queryFn: () => api.read(chatId),
    retry: false,
    refetchOnWindowFocus: false,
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
          subject={subject}
          review={review}
          ownOperation={state.mutation.variables?.operation_id}
          canEdit={!disabled && !pending && !query.isError}
          submit={state.submit}
          latest={lastMessage}
        />
      )}
      <ReviewStatus state={state} disabled={disabled} review={review} />{' '}
    </section>
  );
}

function ReviewBody({
  ownOperation,
  review,
  subject,
  canEdit,
  submit,
  latest,
}: {
  ownOperation: string | undefined;
  review: Review;
  subject: DiscussionBinding;
  canEdit: boolean;
  submit: Submit;
  latest: string | undefined;
}) {
  const last = review.events.at(-1);
  const [visible, setVisible] = useState(last?.operation_id);
  if (
    last?.kind === 'answer' &&
    last.operation_id !== visible &&
    last.operation_id !== ownOperation
  )
    return <Button onClick={() => setVisible(last.operation_id)}>Показать новую редакцию</Button>;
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
      {last && (
        <>
          <strong>{subject.title}</strong>
          <EventDetails event={last} />
        </>
      )}
      {last?.kind === 'applied' ? (
        <Receipt event={last} backlink={subject.backlink} />
      ) : (
        <NextAction review={review} latest={latest} canEdit={canEdit} submit={submit} />
      )}
    </>
  );
}

function EventDetails({ event }: { event: ReviewEvent }) {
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
      <strong>Ответ сохранён · {receipt.author}</strong>
      <p>
        {new Date(receipt.created_at).toLocaleString('ru-RU')} · редакция вопроса{' '}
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

function ReviewActions({ proposal, submit }: { proposal: Variant; submit: Submit }) {
  const [mode, setMode] = useState<'view' | 'edit' | 'reject'>('view');
  const [text, setText] = useState(proposal.answer.text);
  const [basis, setBasis] = useState(proposal.answer.basis);
  const [reason, setReason] = useState('');
  const target = () => ({
    proposal_id: proposal.proposal_id,
    expected_version: proposal.version,
    operation_id: crypto.randomUUID(),
  });
  if (mode === 'view')
    return (
      <>
        <p className="notice">
          Проверьте условия в тексте. Ответ будет записан от вашего имени. Другие вопросы останутся
          без изменений. Проверка конфликта и завершение анализа выполняются отдельно.
        </p>
        <div className="review-actions">
          <Button onClick={() => submit({ ...target(), action: 'apply' })}>Сохранить ответ</Button>
          <Button variant="outline" onClick={() => setMode('edit')}>
            Исправить
          </Button>
          <Button variant="ghost" onClick={() => setMode('reject')}>
            Отклонить предложение
          </Button>
        </div>
      </>
    );
  return (
    <div className="clarification-form">
      {mode === 'edit' ? (
        <>
          <label>
            Ответ со всеми условиями
            <textarea maxLength={16000} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <label>
            Основание
            <textarea maxLength={16000} value={basis} onChange={(e) => setBasis(e.target.value)} />
          </label>
          <Button
            disabled={!text.trim() || !basis.trim()}
            onClick={() => submit({ ...target(), action: 'refine', answer: { text, basis } })}
          >
            Создать новую редакцию
          </Button>
        </>
      ) : (
        <>
          <label>
            Причина отказа
            <textarea
              maxLength={16000}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <Button
            disabled={!reason.trim()}
            onClick={() => submit({ ...target(), action: 'reject', reason })}
          >
            Подтвердить отказ
          </Button>
        </>
      )}
      <Button variant="ghost" onClick={() => setMode('view')}>
        Отмена
      </Button>
    </div>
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
          {state.mutation.variables.action === 'prepare'
            ? 'Готовим предложение…'
            : 'Проверяем результат…'}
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
          Команда не выполнена. Проверьте актуальность вопроса, источников и редакции.{' '}
          {state.mutation.error.message}
        </p>
      )}
    </>
  );
}
function NextAction({
  review,
  latest,
  canEdit,
  submit,
}: {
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
  return <ReadyAction review={review} latest={latest} submit={submit} />;
}

function ReadyAction({
  review,
  latest,
  submit,
}: {
  review: Review;
  latest: string;
  submit: Submit;
}) {
  const last = review.events.at(-1);
  if (last?.kind === 'clarify' && last.message_ids.at(-1) === latest)
    return <p>Дополните ответ в переписке.</p>;
  if (last?.kind === 'answer' && last.message_ids.at(-1) === latest)
    return <ReviewActions key={last.proposal_id} proposal={last} submit={submit} />;
  return (
    <>
      {last?.kind === 'answer' && <p>Есть новые реплики. Подготовьте ответ заново.</p>}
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
