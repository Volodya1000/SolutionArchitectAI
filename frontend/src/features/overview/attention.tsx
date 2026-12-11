import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { Activity, ChevronRight } from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { TaskOverviewData } from '../../shared/api/resources/overview';

export function Attention({ overview }: { overview: TaskOverviewData }) {
  const questions = overview.questions.filter(
    (question) => question.id !== overview.next_action.question?.id,
  );
  return (
    <section className="overview-card" aria-labelledby="overview-attention-title">
      <div className="overview-card-heading">
        <h2 id="overview-attention-title">Требует внимания</h2>
        <Activity size={18} aria-hidden="true" />
      </div>
      {questions.map((question) => (
        <Link className="overview-question" key={question.id} to={question.href}>
          <span className="overview-question-meta">
            <span
              className={`overview-pill overview-tone-${question.blocking ? 'orange' : 'blue'}`}
            >
              {question.blocking ? 'Нужен ответ архитектора' : 'Открытый вопрос'}
            </span>
            <ChevronRight size={16} aria-hidden="true" />
          </span>
          <strong>{displayText(question.text)}</strong>
          {!sameDisplayText(question.text, question.basis) && (
            <span className="overview-description">{displayText(question.basis)}</span>
          )}
        </Link>
      ))}
      {overview.questions.length === 0 && (
        <p className="overview-description">
          {overview.selected_analysis
            ? 'Открытых вопросов в выбранном анализе нет.'
            : 'Вопросы появятся после анализа исходных документов.'}
        </p>
      )}
      {overview.selected_analysis && (
        <>
          {overview.selected_analysis.open_risks_count > 0 && (
            <Link
              className="overview-question"
              to={`/questions?run=${encodeURIComponent(overview.selected_analysis.id)}&tab=risks`}
            >
              <strong>
                Открытых рисков допущений: {overview.selected_analysis.open_risks_count}
              </strong>
              <span className="overview-description">
                Ответы сохранены; допущения ещё требуют проверки.
              </span>
            </Link>
          )}
          <Link
            className="text-link overview-all-questions"
            to={`/questions?run=${encodeURIComponent(overview.selected_analysis.id)}&questions=all`}
          >
            Все вопросы ({overview.selected_analysis.questions_count})
          </Link>
        </>
      )}
    </section>
  );
}
