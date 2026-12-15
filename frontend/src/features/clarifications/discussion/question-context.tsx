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
  question: NonNullable<DiscussionBinding['question']>;
}) {
  const { key } = useTaskScope();
  const { readDiscussionClarifications } = useDiscussionApi();
  const query = useQuery({
    queryKey: [...key, 'discussion-clarifications', subject.chat_id],
    queryFn: () => readDiscussionClarifications(subject.chat_id),
    retry: false,
  });
  const view = query.data;
  const target = view?.questions.find((q) => q.id === question.question_id);
  return (
    <aside className="chat-context discussion-context" aria-label="Контекст вопроса">
      <header className="surface-card discussion-subject">
        <strong>Вопрос · редакция {question.revision}</strong>
        <p>{subject.title}</p>
        <TaskLink className="text-link" to={subject.backlink}>
          Вернуться к вопросу
        </TaskLink>
      </header>
      <section className="surface-card chat-attention">
        <strong>На момент открытия обсуждения</strong>
        {query.isError && <p role="alert">Не удалось загрузить основания.</p>}
        {target?.blocking && <p>Блокирует завершение анализа</p>}
        {target?.mandatory_conflict && <p role="alert">{target.mandatory_conflict}</p>}
        <p>{target?.dependent_decision}</p>
        {view?.requirements.map((r) => (
          <p key={r.id}>
            <strong>Связанное требование</strong> · {r.normalized_text}
          </p>
        ))}
        {subject.version_ids.map((id) => (
          <DiscussionVersion key={id} versionId={id} fragmentId={null} runId={question.run_id} />
        ))}
        {target?.sources.map((s, i) => (
          <PinnedSource key={i} source={s} runId={question.run_id} />
        ))}
        {view?.decisions.map((d) => (
          <p key={d.decision_id}>
            {d.kind === 'answer' ? 'Ответ' : 'Допущение'} · {d.text}
          </p>
        ))}
        {view?.risks.map((r) => (
          <p key={r.id}>Риск · {r.consequences}</p>
        ))}
        {view?.questions
          .filter((q) => q.blocking && q.status === 'open' && q.id !== question.question_id)
          .map((q) => (
            <p key={q.id}>Также блокирует · {q.text}</p>
          ))}
      </section>
    </aside>
  );
}
