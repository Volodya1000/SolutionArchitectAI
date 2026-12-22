import { extractionOptions } from '../../shared/api/queries/extraction-queries';
import { AnalysisOption } from '../../shared/ui/labels/analysis-option';
import { analysisLabel } from '../../shared/ui/labels/resource-labels';
import { DocumentVersionLabel } from '../../shared/ui/labels/document-version-label';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { type DraftView } from '../../shared/api/resources/architecture-entry';
import { processingComplete, readyForDesign } from '../../shared/api/resources/analysis-readiness';
import { ExtractionWarnings } from '../../shared/ui/content/extraction-status-details';
import {
  questionBlocksCompletion,
  type ClarificationView,
} from '../../shared/api/resources/clarifications';
import { type Extraction, type ExtractionSummary } from '../../shared/api/resources/extractions';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useClarifications } from '../../shared/api/queries/use-clarifications';
import { useExtractionHistory } from '../../shared/api/queries/use-extraction-history';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { type useEntryCommand } from './use-entry-command';

type BasisProps = { draft: DraftView | null; command: ReturnType<typeof useEntryCommand> };

export function AnalysisBasis({ draft, command }: BasisProps) {
  const { history, runs } = useExtractionHistory();
  const [search, setSearch] = useSearchParams();
  const runId = search.get('run') ?? draft?.model?.analysis?.run_id ?? '';
  const select = (id: string) => {
    const next = new URLSearchParams(search);
    next.set('run', id);
    next.delete('cycle');
    next.delete('resume');
    void setSearch(next);
  };
  return (
    <section className="entry-panel" aria-labelledby="basis-title">
      <h2 id="basis-title">Основание проектирования</h2>
      <p>Выберите завершённый анализ, чтобы перенести требования в черновик.</p>
      <AnalysisChoices runs={runs} runId={runId} blocked={command.blocked} select={select} />
      <AnalysisHistoryStatus history={history} empty={runs.length === 0} />
      {runId && (
        <SelectedAnalysis
          key={`${runId}:${draft?.version ?? 0}`}
          runId={runId}
          draft={draft}
          command={command}
        />
      )}
    </section>
  );
}
function AnalysisChoices({
  runs,
  runId,
  blocked,
  select,
}: {
  runs: ExtractionSummary[];
  runId: string;
  blocked: boolean;
  select: (id: string) => void;
}) {
  return (
    <label>
      Версия анализа
      <select value={runId} disabled={blocked} onChange={(event) => select(event.target.value)}>
        <option value="">Выберите анализ</option>
        {runId && !runs.some((run) => run.id === runId) && (
          <option value={runId}>Выбранный сохранённый анализ</option>
        )}
        {runs.map((run) => (
          <AnalysisOption key={run.id} run={run} />
        ))}
      </select>
    </label>
  );
}
function AnalysisHistoryStatus({
  history,
  empty,
}: {
  history: ReturnType<typeof useExtractionHistory>['history'];
  empty: boolean;
}) {
  return (
    <>
      {history.isPending && <p role="status">Загружаем анализы…</p>}
      {history.isError && (
        <QueryError
          error={history.error}
          retry={() => {
            void history.refetch();
          }}
        />
      )}
      {history.hasNextPage && (
        <Button
          variant="ghost"
          onClick={() => {
            void history.fetchNextPage();
          }}
        >
          Ещё анализы
        </Button>
      )}
      {history.isSuccess && empty && (
        <p>
          Анализов пока нет. <TaskLink to="/documents">Загрузить BRD</TaskLink>
        </p>
      )}
    </>
  );
}
function SelectedAnalysis({ runId, draft, command }: BasisProps & { runId: string }) {
  const scope = useTaskScope();
  const extraction = useQuery({
    ...extractionOptions(scope, runId),
    retry: false,
  });
  const clarification = useClarifications(runId, true, extraction.data?.status);
  if (extraction.isPending || clarification.isPending)
    return <p role="status">Проверяем выбранный анализ…</p>;
  if (extraction.isError)
    return (
      <QueryError
        error={extraction.error}
        retry={() => {
          void extraction.refetch();
        }}
      />
    );
  if (clarification.isError)
    return (
      <QueryError
        error={clarification.error}
        retry={() => {
          void clarification.refetch();
        }}
      />
    );
  return (
    <AnalysisImportForm
      run={extraction.data}
      view={clarification.data}
      draft={draft}
      command={command}
    />
  );
}
function exactLink(search: URLSearchParams, view: ClarificationView) {
  return (
    (!search.has('cycle') || search.get('cycle') === String(view.cycle)) &&
    (!search.has('resume') || search.get('resume') === String(view.resume_version))
  );
}
function isImported(draft: DraftView | null, run: Extraction, view: ClarificationView) {
  const analysis = draft?.model?.analysis;
  return (
    analysis?.run_id === run.id &&
    analysis.cycle === view.cycle &&
    analysis.resume_version === view.resume_version
  );
}
function AnalysisImportForm({
  run,
  view,
  draft,
  command,
}: BasisProps & { run: Extraction; view: ClarificationView }) {
  const [search] = useSearchParams();
  const [confirmed, setConfirmed] = useState<string | null>(null);
  const complete = readyForDesign(run, view);
  const exact = exactLink(search, view);
  const identity = JSON.stringify([
    run.id,
    run.version_ids,
    view.cycle,
    view.resume_version,
    draft?.version ?? 0,
  ]);
  const allowed = complete && exact && !command.blocked;
  const submit = () =>
    command.mutation.mutate({
      kind: 'analysis',
      body: {
        operation_id: crypto.randomUUID(),
        expected_version: draft?.version ?? 0,
        run_id: run.id,
        expected_cycle: view.cycle,
        expected_resume_version: view.resume_version,
      },
    });
  return (
    <div className="selected-basis">
      <p className="entry-identity">
        {analysisLabel(run)} {view.cycle > 0 && ` · Уточнение №${view.cycle + 1}`}
      </p>
      <ul className="evidence-list">
        {run.version_ids.map((versionId) => (
          <li key={versionId}>
            <DocumentVersionLabel versionId={versionId} />
          </li>
        ))}
      </ul>
      <p>
        {draft && `Текущий черновик №${draft.version}. `} Требований в анализе:{' '}
        {view.requirements.length}.
      </p>
      <TaskLink to={`/requirements?run=${run.id}`}>Открыть анализ и источники</TaskLink>
      <details>
        <summary>Сведения об анализе</summary>
        <p>Версия продолжения: {view.resume_version}</p>
        <p>ID анализа: {run.id}</p>
      </details>
      <ExtractionWarnings warnings={run.coverage.warnings} />
      <AnalysisReadiness run={run} complete={complete} exact={exact} view={view} />
      {isImported(draft, run, view) ? (
        <p role="status">Требования этого анализа уже в черновике.</p>
      ) : (
        <>
          <label className="entry-confirm">
            <input
              type="checkbox"
              checked={confirmed === identity}
              disabled={!allowed}
              onChange={(event) => setConfirmed(event.target.checked ? identity : null)}
            />{' '}
            Использовать анализ для проектирования
          </label>
          <Button disabled={confirmed !== identity || !allowed} onClick={submit}>
            Принять анализ в черновик
          </Button>
        </>
      )}
    </div>
  );
}
function AnalysisReadiness({
  run,
  complete,
  exact,
  view,
}: {
  view: ClarificationView;
  run: Extraction;
  complete: boolean;
  exact: boolean;
}) {
  return (
    <>
      {!complete && (
        <p role="alert">
          {processingComplete(run)
            ? 'Для перехода к архитектуре сначала ответьте на блокирующие вопросы.'
            : 'Обработка источников неполная. Проверьте документы и повторите анализ.'}
        </p>
      )}
      {!complete && view.questions.some(questionBlocksCompletion) && (
        <TaskLink
          className="button button-outline"
          to={`/questions?run=${run.id}&questions=blocking`}
        >
          К блокирующим вопросам ({view.questions.filter(questionBlocksCompletion).length})
        </TaskLink>
      )}
      {!exact && (
        <p role="alert">
          Ссылка указывает на другой цикл. Откройте актуальный анализ и снова перейдите к
          проектированию.
        </p>
      )}
    </>
  );
}
