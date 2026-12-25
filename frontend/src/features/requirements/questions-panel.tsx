import { useEffect, useRef } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import {
  questionBlocksCompletion,
  type ClarificationView,
} from '../../shared/api/resources/clarifications';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { AddendumLinks } from '../documents';
import { ClarificationQuestions, ClarificationRisks, type QuestionFilter } from '../clarifications';

export function QuestionsPanel({ view }: { view: ClarificationView }) {
  const [search, setSearch] = useSearchParams();
  const { hash } = useLocation();
  const selected = selectedQuestion(search, hash);
  const focused = useRef<HTMLElement | null>(null);
  const filter = search.get('questions') ?? 'open';
  const risks = showingRisks(search, hash);
  const open = view.questions.filter((question) => question.status === 'open').length;
  const unresolved = view.risks.filter((risk) => risk.status === 'open').length;
  const blockers = view.questions.filter(questionBlocksCompletion).length;
  const counts = { open, all: view.questions.length, blocking: blockers, risks: unresolved };
  const labels = {
    open: 'Открытые',
    all: 'Все вопросы',
    blocking: 'Блокирующие',
    risks: 'Открытые риски',
  };
  const compactLabels = {
    open: 'Открытые',
    all: 'Все вопросы',
    blocking: 'Блокирующие',
    risks: 'Риски',
  };
  useEffect(() => {
    const id = selected
      ? `question-${selected}`
      : search.has('risk')
        ? `risk-${search.get('risk') ?? ''}`
        : hash.slice(1);
    const target = id ? document.getElementById(id) : null;
    if (target && target !== focused.current) {
      target.scrollIntoView?.({ block: 'center' });
      target.focus();
    }
    focused.current = target;
  }, [selected, search, hash, view]);
  function select(value: string) {
    const next = new URLSearchParams({ run: view.run_id, questions: value });
    if (value === 'risks') next.set('tab', 'risks');
    void setSearch(next);
  }
  const questionFilter = readFilter(filter);
  return (
    <section className="questions-register" aria-label="Уточнения по требованиям">
      <div className="register-kinds" aria-label="Фильтр вопросов">
        {(['open', 'all', 'blocking', 'risks'] as const).map((value) => (
          <button
            type="button"
            key={value}
            aria-label={`${labels[value]} ${counts[value]}`}
            title={labels[value]}
            aria-pressed={risks ? value === 'risks' : value === questionFilter}
            onClick={() => select(value)}
          >
            <span className="question-filter-full">{labels[value]}</span>
            <span className="question-filter-compact" aria-hidden="true">
              {compactLabels[value]}
            </span>{' '}
            <span>{counts[value]}</span>
          </button>
        ))}
      </div>
      {selected && !view.questions.some((question) => question.id === selected) && (
        <p role="alert" className="notice error-text">
          Вопрос не найден в выбранном анализе. Он мог измениться после продолжения анализа.
        </p>
      )}
      {risks ? (
        <RiskPanel view={view} />
      ) : (
        <ClarificationQuestions
          view={view}
          filter={questionFilter}
          selectedQuestionId={selected}
          tabbed
        />
      )}
      {!risks && unresolved > 0 && (
        <p className="notice">
          <Link
            className="text-link"
            to={`/questions?run=${encodeURIComponent(view.run_id)}&tab=risks`}
          >
            Открытых рисков допущений: {unresolved}
          </Link>
        </p>
      )}
      {!risks && <EmptyQuestionHint view={view} />}
      <AddendumLinks view={view} />
    </section>
  );
}

function EmptyQuestionHint({ view }: { view: ClarificationView }) {
  if (view.questions.length || !view.initialized || view.resume_pending) return null;
  return (
    <p className="notice">
      ИИ не запросил уточнений по выбранным документам. Проверьте полноту требований и условия
      ошибок.{' '}
      <Link className="text-link" to={'/requirements?run=' + view.run_id}>
        Проверить требования
      </Link>
    </p>
  );
}
function selectedQuestion(search: URLSearchParams, hash: string) {
  return search.get('question') ?? (hash.startsWith('#question-') ? hash.slice(10) : null);
}
function showingRisks(search: URLSearchParams, hash: string) {
  return search.get('tab') === 'risks' || search.has('risk') || hash.startsWith('#risk-');
}
function readFilter(value: string): QuestionFilter {
  return value === 'blocking' || value === 'all' ? value : 'open';
}

function RiskPanel({ view }: { view: ClarificationView }) {
  const [search] = useSearchParams();
  const { hash } = useLocation();
  if (search.has('risk') || hash.startsWith('#risk-'))
    return <ClarificationRisks view={view} tabbed />;
  const open = { ...view, risks: view.risks.filter((risk) => risk.status === 'open') };
  const closed = { ...view, risks: view.risks.filter((risk) => risk.status !== 'open') };
  return (
    <>
      <ClarificationRisks view={open} tabbed />
      {closed.risks.length > 0 && (
        <details>
          <summary>Завершённые риски: {closed.risks.length}</summary>
          <ClarificationRisks view={closed} tabbed />
        </details>
      )}
    </>
  );
}
