import { questionSummary } from '../../../shared/ui/content/question-summary';
import type { ClarificationView } from '../../../shared/api/resources/clarifications';
import { useQuery } from '@tanstack/react-query';
import {
  type DiscussionBinding,
  useDiscussionApi,
} from '../../../shared/api/resources/discussions';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { PinnedSource } from './discussion-subject';
import { DiscussionVersion } from './discussion-version';

export function QuestionContext({
  subject,
  question,
}: {
  subject: DiscussionBinding;
  question: NonNullable<DiscussionBinding['question'] | DiscussionBinding['assumption']>;
}) {
  const { key } = useTaskScope();
  const { readDiscussionClarifications } = useDiscussionApi();
  const query = useQuery({
    queryKey: [...key, 'discussion-clarifications', subject.chat_id],
    queryFn: () => readDiscussionClarifications(subject.chat_id),
    retry: false,
  });
  const view = query.data;
  const target = view?.questions[0];
  return (
    <aside
      className="chat-context discussion-context question-chat-context"
      aria-label="Контекст вопроса"
    >
      <SubjectHeading subject={subject} revision={question.revision} />
      <details className="surface-card chat-attention">
        <summary>Вопрос и источники на момент открытия</summary>
        {questionSummary(subject.title) !== subject.title && <p>{subject.title}</p>}
        {query.isError && <p role="alert">Не удалось загрузить основания.</p>}
        {target?.blocking && <p className="question-tag">Блокирует завершение анализа</p>}
        {target && <QuestionConsequences target={target} />}
        {view?.requirements.map((r, i) => (
          <p key={r.id}>
            <TaskLink
              className="text-link"
              to={'/requirements?run=' + question.run_id + '&tab=requirements&requirement=' + r.id}
            >
              Связанное требование{view.requirements.length > 1 ? ' ' + (i + 1) : ''} ·{' '}
              {r.normalized_text.split(/[.!?]\s/u)[0]}
            </TaskLink>
          </p>
        ))}
        {subject.version_ids.map((id) => (
          <DiscussionVersion key={id} versionId={id} fragmentId={null} runId={question.run_id} />
        ))}
        {target?.sources.map((s, i) => (
          <PinnedSource
            key={i}
            source={s}
            runId={question.run_id}
            displayedText={s.quote}
            linkLabel={'Открыть источник' + (target.sources.length > 1 ? ' ' + (i + 1) : '')}
          />
        ))}
        {view && <Dependencies view={view} id={contextQuestionId(question, target)} />}{' '}
      </details>
    </aside>
  );
}

function SubjectHeading({ subject, revision }: { subject: DiscussionBinding; revision: number }) {
  return (
    <header className="surface-card discussion-subject">
      <strong>
        {subject.assumption ? 'Допущение' : 'Вопрос'} · редакция {revision}
      </strong>
      <p>{questionSummary(subject.title)}</p>
      <TaskLink className="text-link" to={subject.backlink}>
        Вернуться к вопросу
      </TaskLink>
    </header>
  );
}
function contextQuestionId(
  question: NonNullable<DiscussionBinding['question'] | DiscussionBinding['assumption']>,
  target: ClarificationView['questions'][number] | undefined,
) {
  return 'question_id' in question ? question.question_id : (target?.id ?? '');
}

function Dependencies({ view, id }: { view: ClarificationView; id: string }) {
  return (
    <>
      {' '}
      {view.decisions.map((d) => (
        <p key={d.decision_id}>
          {d.kind === 'answer' ? 'Ответ' : 'Допущение'} · {d.text}
        </p>
      ))}
      {view.risks.map((r) => (
        <div key={r.id}>
          <p>Риск · {r.consequences}</p>
          <p>Меры снижения · {r.mitigation}</p>
          <TaskLink
            className="text-link"
            to={`/questions?run=${view.run_id}&tab=risks#risk-${r.id}`}
          >
            Вернуться к мерам снижения
          </TaskLink>
        </div>
      ))}
      {view.questions
        .filter((q) => q.blocking && q.status === 'open' && q.id !== id)
        .map((q) => (
          <p key={q.id}>Также блокирует · {q.text}</p>
        ))}
    </>
  );
}

function QuestionConsequences({ target }: { target: ClarificationView['questions'][number] }) {
  return (
    <>
      {target.mandatory_conflict && <p role="alert">{target.mandatory_conflict}</p>}
      <p>{target.dependent_decision}</p>
    </>
  );
}
