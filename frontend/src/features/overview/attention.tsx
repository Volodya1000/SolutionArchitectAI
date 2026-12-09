import { Activity, ChevronRight } from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/task-link';
import type { TaskOverviewData } from '../../shared/api/overview';

export function Attention({ overview }: { overview: TaskOverviewData }) {
  return (
    <section className="overview-card" aria-labelledby="overview-attention-title">
      <div className="overview-card-heading">
        <h2 id="overview-attention-title">Требует внимания</h2>
        <Activity size={18} aria-hidden="true" />
      </div>
      {overview.questions.map((question) => (
        <Link className="overview-question" key={question.id} to={question.href}>
          <span className="overview-question-meta">
            <span
              className={`overview-pill overview-tone-${question.blocking ? 'orange' : 'blue'}`}
            >
              {question.blocking ? 'Нужен ответ архитектора' : 'Открытый вопрос'}
            </span>
            <ChevronRight size={16} aria-hidden="true" />
          </span>
          <strong>{question.text}</strong>
          <span className="overview-description">{question.basis}</span>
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
        <Link
          className="text-link overview-all-questions"
          to={`/requirements?run=${encodeURIComponent(overview.selected_analysis.id)}&tab=clarifications`}
        >
          Все вопросы ({overview.selected_analysis.questions_count})
        </Link>
      )}
    </section>
  );
}
