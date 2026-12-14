import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { useQuery } from '@tanstack/react-query';
import { useClarifications } from '../../shared/api/queries/use-clarifications';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useExtractionApi } from '../../shared/api/resources/extractions';
import { errorText } from '../../shared/api/transport/resource-client';
import { ExtractionWarnings } from '../../shared/ui/content/extraction-status-details';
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
      {overview.selected_analysis && <AnalysisObstacles run={overview.selected_analysis} />}
      {questions.map((question) => (
        <Link className="overview-question" key={question.id} to={question.href}>
          <span className="overview-question-meta">
            <span
              className={`overview-pill overview-tone-${question.blocking ? 'orange' : 'blue'}`}
            >
              {question.blocking ? 'Блокирующий вопрос' : 'Открытый вопрос'}
            </span>
            <ChevronRight size={16} aria-hidden="true" />
          </span>
          <strong>{displayText(question.text)}</strong>
          {!sameDisplayText(question.text, question.basis) && (
            <span className="overview-description">{displayText(question.basis)}</span>
          )}
        </Link>
      ))}
      {!overview.selected_analysis?.open_questions_count &&
        !overview.selected_analysis?.open_risks_count && (
          <p className="overview-description">
            {overview.selected_analysis
              ? 'Открытых вопросов в выбранном анализе нет.'
              : 'Вопросы появятся после анализа исходных документов.'}
          </p>
        )}
      {overview.selected_analysis && (
        <Link
          className="text-link overview-all-questions"
          to={`/questions?run=${encodeURIComponent(overview.selected_analysis.id)}&questions=all`}
        >
          Все вопросы ({overview.selected_analysis.questions_count})
        </Link>
      )}
    </section>
  );
}

type Analysis = NonNullable<TaskOverviewData['selected_analysis']>;

function AnalysisObstacles({ run }: { run: Analysis }) {
  const stopped = run.status === 'failed' || run.status === 'cancelled';
  return (
    <>
      {(stopped || (run.status === 'completed' && !run.coverage_complete)) && (
        <IncompleteAnalysis run={run} />
      )}
      {run.open_risks_count > 0 && <OpenRisks run={run} />}
    </>
  );
}

function IncompleteAnalysis({ run }: { run: Analysis }) {
  const { key } = useTaskScope();
  const { readExtraction } = useExtractionApi();
  const query = useQuery({
    queryKey: taskKeys(key).extraction(run.id),
    queryFn: () => readExtraction(run.id),
    retry: false,
  });
  const data = query.data;
  const title =
    run.status === 'cancelled'
      ? 'Анализ отменён'
      : run.status === 'failed'
        ? 'Анализ остановлен'
        : 'Проверьте полноту анализа';
  return (
    <Link className="overview-question" to={run.href}>
      <strong>{title}</strong>
      {query.isPending && <p role="status">Загружаем сведения об анализе…</p>}
      {query.isError && <p>Не удалось обновить сведения об анализе.</p>}
      {data && (
        <>
          <p className="overview-description">
            Обработано фрагментов: {data.coverage.processed_fragments} из{' '}
            {data.coverage.total_fragments}.
          </p>
          {data.error_code && (
            <p>
              {errorText(
                data.error_code,
                'Причина ошибки указана в технических сведениях анализа.',
              )}
            </p>
          )}
          <ExtractionWarnings warnings={data.coverage.warnings} />
        </>
      )}
      <span className="text-link">Открыть результат и дальнейшие действия</span>
    </Link>
  );
}

function OpenRisks({ run }: { run: Analysis }) {
  const query = useClarifications(run.id);
  const risks = query.data?.risks.filter((risk) => risk.status === 'open');
  const href = '/questions?run=' + encodeURIComponent(run.id) + '&tab=risks';
  if (query.isError || !risks || risks.length !== run.open_risks_count)
    return (
      <Link className="overview-question" to={href}>
        <strong>Открытых рисков допущений: {run.open_risks_count}</strong>
        <span className="overview-description">
          {query.isPending ? 'Загружаем риски…' : 'Сверьте актуальный список рисков в вопросах.'}
        </span>
      </Link>
    );
  return risks.map((risk) => (
    <Link key={risk.id} className="overview-question" to={href + '&risk=' + risk.id}>
      <span className="overview-question-meta">
        <span className="overview-pill overview-tone-orange">Открытый риск допущения</span>
        <ChevronRight size={16} aria-hidden="true" />
      </span>
      <strong>{displayText(risk.consequences)}</strong>
      <span className="overview-description">{displayText(risk.mitigation)}</span>
    </Link>
  ));
}
