import { questionSummary } from '../../../shared/ui/content/question-summary';
import { useLocation, useSearchParams } from 'react-router';
import {
  questionBlocksCompletion,
  type Question,
} from '../../../shared/api/resources/clarifications';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { displayTitle } from '../../../shared/ui/content/display-text';

function headline(question: Question) {
  const line =
    questionSummary(question.text)
      .trim()
      .split(/(?<=[.?!])\s+/u)[0] ?? question.text;
  const topic = line.replace(/^Уточните /u, '').replace(/\.$/u, '');
  const title = displayTitle(topic, 'Вопрос', 105);
  return title.charAt(0).toLocaleUpperCase('ru') + title.slice(1);
}

export function QuestionIndex({
  questions,
  active,
  runId,
}: {
  questions: Question[];
  active: Question;
  runId: string;
}) {
  const [search] = useSearchParams();
  const { pathname } = useLocation();
  return (
    <nav className="question-index" aria-label="Список вопросов">
      <strong>
        Вопросы{' '}
        <span>
          {questions.findIndex((q) => q.id === active.id) + 1} из {questions.length}
        </span>
      </strong>
      {questions.map((q, i) => {
        const next = new URLSearchParams(search);
        next.set('run', runId);
        next.set('question', q.id);
        next.delete('requirement');
        const status =
          q.status === 'answered'
            ? 'Дан ответ'
            : questionBlocksCompletion(q)
              ? 'Блокирует анализ'
              : q.status === 'assumed'
                ? 'Допущение'
                : 'Открыт';
        return (
          <TaskLink
            key={q.id}
            to={pathname + '?' + next.toString()}
            aria-current={q.id === active.id ? 'true' : undefined}
            title={q.text}
          >
            <span className="question-number">{i + 1}</span>
            <span>
              {headline(q)}
              <small>{status}</small>
            </span>
          </TaskLink>
        );
      })}
    </nav>
  );
}
