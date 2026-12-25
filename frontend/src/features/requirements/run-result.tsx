import { useEffect, useRef } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import {
  questionBlocksCompletion,
  type ClarificationView,
} from '../../shared/api/resources/clarifications';
import { type Extraction, type Requirement } from '../../shared/api/resources/extractions';
import { useClarifications } from '../../shared/api/queries/use-clarifications';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { ClarificationQuestions, ClarificationRisks, type QuestionFilter } from '../clarifications';
import { DesignEntry } from './design-entry';
import { ExtractionResult } from './extraction-result';
import { ResultTabs, type ResultTab } from './result-tabs';
import { resultLocation } from './result-location';
import { QuestionsPanel } from './questions-panel';

export function RunResult({
  run,
  questionsPage = false,
}: {
  run: Extraction;
  questionsPage?: boolean;
}) {
  const query = useClarifications(run.id, true, run.status);
  const [search, setSearch] = useSearchParams();
  const location = useLocation();
  const { tab, questionId, targetId } = resultLocation(search, location.hash);
  const filter = questionFilter(search.get('questions'));
  const view = query.data;
  const requirements: Requirement[] = view?.initialized ? view.requirements : run.requirements;
  const blockers = view?.questions.filter(questionBlocksCompletion) ?? [];
  function select(next: ResultTab, onlyBlockers = false) {
    const parameters = new URLSearchParams(search);
    parameters.set('run', run.id);
    parameters.set('tab', next);
    parameters.delete('question');
    parameters.delete('risk');
    if (onlyBlockers) parameters.set('questions', 'blocking');
    else parameters.delete('questions');
    void setSearch(parameters);
  }
  const firstBlocker = blockers[0]?.id;
  const focusedTarget = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const blocker = tab === 'clarifications' && filter === 'blocking' ? firstBlocker : null;
    const id = targetId ?? (blocker ? `question-${blocker}` : null);
    // RequirementTable owns row focus and restores both scroll containers.
    if (tab === 'requirements' && id?.startsWith('requirement-')) return;
    focusedTarget.current = focusResultTarget(id, focusedTarget.current);
  }, [tab, filter, firstBlocker, targetId, view]);
  if (questionsPage) return <QuestionResult query={query} />;
  return (
    <div className="run-result">
      <div className="register-result-context">
        <ResultTabs
          selected={tab}
          select={(next) => select(next)}
          counts={tabCounts(view, requirements)}
        />
        <AnalysisRound view={view} />
        <DesignEntry run={run} view={view} />
      </div>
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      {(['requirements', 'clarifications', 'risks'] as const).map((panel) => (
        <section
          key={panel}
          role="tabpanel"
          id={`result-panel-${panel}`}
          aria-labelledby={`result-tab-${panel}`}
          hidden={tab !== panel}
        >
          {tab === panel && (
            <ResultPanel
              tab={tab}
              run={run}
              query={query}
              requirements={requirements}
              filter={filter}
              questionId={questionId}
              showAll={() => select('clarifications')}
            />
          )}
        </section>
      ))}{' '}
      <WaitingNotice
        count={blockers.length}
        open={() => {
          select('clarifications', true);
        }}
      />
    </div>
  );
}

function focusResultTarget(id: string | null, previous: HTMLElement | null) {
  const target = id ? document.getElementById(id) : null;
  if (target && target !== previous) {
    target.scrollIntoView?.({ block: 'center' });
    target.focus();
  }
  return target;
}

function tabCounts(view: ClarificationView | undefined, requirements: Requirement[]) {
  return {
    requirements: requirements.length,
    clarifications: view?.questions.length ?? 0,
    risks: view?.risks.length ?? 0,
  };
}

function questionFilter(value: string | null): QuestionFilter {
  return value === 'blocking' || value === 'open' ? value : 'all';
}

function WaitingNotice({ count, open }: { count: number; open: () => void }) {
  if (count === 0) return null;
  return (
    <section className="waiting-notice" aria-label="Анализ ожидает решения">
      <div>
        <strong>Для продолжения нужны решения архитектора</strong>
        <p>
          Блокирующих вопросов: {count}. Откройте вопросы и сохраните ответ или проверьте допущение.
        </p>
      </div>
      <Button type="button" onClick={open}>
        Открыть блокирующие вопросы
      </Button>
    </section>
  );
}

function ResultPanel({
  tab,
  run,
  query,
  requirements,
  filter,
  questionId,
  showAll,
}: {
  tab: ResultTab;
  run: Extraction;
  query: ReturnType<typeof useClarifications>;
  requirements: Requirement[];
  filter: QuestionFilter;
  questionId: string | null;
  showAll: () => void;
}) {
  if (tab === 'requirements')
    return (
      <ExtractionResult
        runId={run.id}
        candidates={requirements}
        createdAt={run.created_at}
        questions={query.data?.questions ?? []}
        decisions={query.data?.decisions ?? []}
      />
    );
  if (query.isPending) return <p role="status">Загружаем уточнения…</p>;
  if (!query.data) return null;
  if (tab === 'risks') return <ClarificationRisks view={query.data} tabbed />;
  return (
    <QuestionPanel view={query.data} filter={filter} questionId={questionId} showAll={showAll} />
  );
}

function QuestionPanel({
  view,
  filter,
  questionId,
  showAll,
}: {
  view: ClarificationView;
  filter: QuestionFilter;
  questionId: string | null;
  showAll: () => void;
}) {
  const missingQuestion =
    questionId !== null && !view.questions.some((question) => question.id === questionId);
  return (
    <>
      {missingQuestion && (
        <p className="notice error-text" role="alert">
          Вопрос не найден в выбранном анализе. Он мог измениться после продолжения анализа.
        </p>
      )}
      {(filter !== 'all' || missingQuestion) && (
        <Button type="button" variant="ghost" onClick={showAll}>
          Показать все вопросы
        </Button>
      )}
      <ClarificationQuestions view={view} filter={filter} selectedQuestionId={questionId} tabbed />
    </>
  );
}

function QuestionResult({ query }: { query: ReturnType<typeof useClarifications> }) {
  return (
    <div className="run-result">
      {query.isPending && <p role="status">Загружаем уточнения…</p>}
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      {query.data && <QuestionsPanel view={query.data} />}
    </div>
  );
}

function AnalysisRound({ view }: { view: ClarificationView | undefined }) {
  if (!view || view.cycle === 0) return null;
  return <span className="notice">Уточнение №{view.cycle + 1}</span>;
}
