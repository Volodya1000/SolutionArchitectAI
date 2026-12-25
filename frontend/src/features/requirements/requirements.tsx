import { extractionOptions } from '../../shared/api/queries/extraction-queries';
import { AnalysisOption } from '../../shared/ui/labels/analysis-option';
import { analysisLabel } from '../../shared/ui/labels/resource-labels';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { useTaskScope } from '../../shared/api/scope/task-context';
import {
  extractionActive,
  type Extraction,
  type ExtractionSummary,
} from '../../shared/api/resources/extractions';
import {
  useExtractionHistory,
  useExtractionStatus,
} from '../../shared/api/queries/use-extraction-history';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { Button } from '../../shared/ui/button';
import { RegisterComparison } from './register-comparison';
import { RunStatus } from './run-status';
import { RunResult } from './run-result';
import { ReviewCoverage } from './review-coverage';
import { ExtractionRetry } from './extraction-retry';
import { fragmentCoverageReady } from '../../shared/api/resources/analysis-readiness';
import { ExtractionWarnings } from '../../shared/ui/content/extraction-status-details';
import { ExtractionCoverageNotice } from './coverage-notice';

function registerHeading(questionsPage: boolean) {
  return questionsPage
    ? { title: 'Вопросы', label: 'Рабочая область вопросов' }
    : { title: 'Требования', label: 'Рабочая область требований' };
}

export function Requirements({ questionsPage = false }: { questionsPage?: boolean }) {
  const [search, setSearch] = useSearchParams();
  const { history, runs } = useExtractionHistory();
  const selectedId = search.get('run') ?? runs[0]?.id;
  const heading = registerHeading(questionsPage);
  return (
    <div
      className="workspace-content"
      role="region"
      aria-label={heading.label}
      // A named scroll region needs a tab stop for native keyboard scrolling.
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
    >
      <div className="page-intro register-intro">
        <h1>{heading.title}</h1>
        {!questionsPage && <RegisterComparison runs={runs} selectedId={selectedId} />}
      </div>
      {history.isPending && <p role="status">Загружаем историю извлечений…</p>}
      {history.isError && (
        <QueryError
          error={history.error}
          retry={() => {
            void history.refetch();
          }}
        />
      )}
      {history.data && (
        <ExtractionHistory
          runs={runs}
          selectedId={selectedId}
          select={(id) => setSearch({ run: id })}
        />
      )}
      {history.hasNextPage && (
        <Button
          variant="outline"
          disabled={history.isFetchingNextPage}
          onClick={() => {
            void history.fetchNextPage();
          }}
        >
          Загрузить ещё анализы
        </Button>
      )}
      {selectedId && (
        <RunPanel
          key={selectedId}
          id={selectedId}
          initial={runs.find((run) => run.id === selectedId)}
          questionsPage={questionsPage}
        />
      )}
      <RegisterIntro questionsPage={questionsPage} selectedId={selectedId} />
    </div>
  );
}

function ExtractionHistory({
  runs,
  selectedId,
  select,
}: {
  runs: ExtractionSummary[];
  selectedId: string | undefined;
  select: (id: string) => void;
}) {
  if (runs.length === 0)
    return selectedId ? null : (
      <p className="notice">Извлечений пока нет. Загрузите документы и запустите анализ.</p>
    );
  const selectedRun = runs.find((run) => run.id === selectedId);
  return (
    <details className="analysis-picker">
      <summary>
        Сменить анализ{' '}
        <span className="analysis-selected">
          · {selectedRun ? analysisLabel(selectedRun) : 'Сохранённый анализ'}
        </span>
      </summary>
      <label className="field-label">
        История извлечений
        <select
          aria-label="История извлечений"
          value={selectedId}
          onChange={(event) => select(event.target.value)}
        >
          {selectedId && !runs.some((run) => run.id === selectedId) && (
            <option value={selectedId}>Выбранный сохранённый анализ</option>
          )}
          {runs.map((run) => (
            <AnalysisOption key={run.id} run={run} />
          ))}
        </select>
      </label>
    </details>
  );
}

function RunPanel({
  id,
  initial,
  questionsPage,
}: {
  id: string;
  initial: ExtractionSummary | undefined;
  questionsPage: boolean;
}) {
  const scope = useTaskScope();
  const status = useExtractionStatus(id, initial);
  const run = useQuery({
    ...extractionOptions(scope, id),
    enabled: status.data ? !extractionActive(status.data) : false,
    staleTime: 0,
  });
  return (
    <>
      {status.isPending && <p role="status">Загружаем состояние анализа…</p>}
      {status.isError && (
        <QueryError
          error={status.error}
          retry={() => {
            void status.refetch();
          }}
        />
      )}
      <AnalysisStatus status={status.data} run={run.data} />
      <ExtractionRetry run={status.data} runId={id} />
      {status.data && <ReviewCoverage run={status.data} />}
      {run.isLoading && <p role="status">Загружаем результат…</p>}
      {run.isError && (
        <QueryError
          error={run.error}
          retry={() => {
            void run.refetch();
          }}
        />
      )}
      {run.data && (
        <RunResult run={withCurrentStatus(run.data, status.data)} questionsPage={questionsPage} />
      )}
      <CompletedAnalysis status={status.data} run={run.data} />
    </>
  );
}

function withCurrentStatus(run: Extraction, status: ExtractionSummary | undefined): Extraction {
  return { ...run, status: status?.status ?? run.status };
}

function RegisterIntro({
  questionsPage,
  selectedId,
}: {
  questionsPage: boolean;
  selectedId: string | undefined;
}) {
  const query = selectedId ? `?run=${encodeURIComponent(selectedId)}` : '';
  return (
    <div className="page-intro register-intro">
      <Link className="text-link" to={`/${query}`}>
        Вернуться к обзору проектирования
      </Link>
      <details>
        <summary>Об анализе требований</summary>
        <p>
          {questionsPage
            ? 'Уточнения по требованиям: ответы архитектора, допущения и риски выбранного анализа.'
            : 'Результаты анализа — кандидаты для проверки. Цитаты сверены с исходным текстом; это не подтверждает правильность формулировок и категорий.'}
        </p>
        <Link className="text-link" to={`/documents${query}`}>
          Выбрать документы для нового анализа
        </Link>
      </details>
    </div>
  );
}

function AnalysisStatus({
  status,
  run,
}: {
  status: ExtractionSummary | undefined;
  run: Extraction | undefined;
}) {
  if (!status || status.status === 'completed' || status.status === 'waiting_input')
    return <CoverageWarning run={run} />;
  return <RunStatus run={status} coverage={run?.coverage} />;
}
function CoverageWarning({ run }: { run: Extraction | undefined }) {
  if (!run) return null;
  return (
    <>
      {!fragmentCoverageReady(run.coverage) && (
        <ExtractionCoverageNotice coverage={run.coverage} alert />
      )}
      <ExtractionWarnings warnings={run.coverage.warnings} />
    </>
  );
}
function CompletedAnalysis({
  status,
  run,
}: {
  status: ExtractionSummary | undefined;
  run: Extraction | undefined;
}) {
  const [open, setOpen] = useState(false);
  if (!status || !['completed', 'waiting_input'].includes(status.status)) return null;
  return (
    <details className="analysis-details" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        {status.status === 'completed' ? 'Извлечение завершено' : 'Ожидает ответа архитектора'} ·
        сведения об анализе
      </summary>
      {open && <RunStatus run={status} coverage={run?.coverage} />}
    </details>
  );
}
