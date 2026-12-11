import type { CheckJournal } from '../../shared/api/resources/formal-checks';
import { formalCheckError } from '../../shared/api/resources/formal-checks';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { useFormalChecks } from './check-state';
import { CheckSnapshotPicker, CheckHistoryPicker } from './check-selection';
import { CheckSummaryPanel } from './check-summary';
import { FullCheckJournal, SignificantChecks } from './check-journal';
import { CheckDetails } from './check-details';
import { ManualCoverageRegister, CheckRiskRegister, OtherHumanDecisions } from './manual-register';
import { CoverageForm } from './coverage-form';
import { RiskVerificationForm } from './risk-verification-form';

export function FormalChecksPage() {
  const state = useFormalChecks();
  const invalid = state.invalidRun || state.invalidSource || state.mismatch;
  return (
    <section className="workspace-content formal-checks-page" aria-labelledby="formal-checks-title">
      <header className="formal-heading">
        <div>
          <h1 id="formal-checks-title">Проверки</h1>
          <p>Формальные результаты и решения человека по закреплённой редакции</p>
        </div>
        <CheckSnapshotPicker state={state} />
      </header>
      <ReadNotice query={state.sources} pending="Загружаем редакции модели…" />
      <CheckHistoryPicker state={state} />
      <ReadNotice query={state.runs} pending="Загружаем историю проверок…" />
      {state.runId && <ReadNotice query={state.run} pending="Открываем сохранённый запуск…" />}
      {invalid && (
        <p className="notice error-text" role="alert">
          Ссылка на проверку или редакцию некорректна либо запуск относится к другому снимку.
          Выберите нужную редакцию и запуск из истории.
        </p>
      )}
      {!invalid && (
        <ReadNotice query={state.journal} pending="Открываем журнал выбранной редакции…" />
      )}
      <EmptyChecksState state={state} />
      {state.journal.data && !invalid && (
        <CheckContents journal={state.journal.data} state={state} />
      )}
    </section>
  );
}

function CheckContents({
  journal,
  state,
}: {
  journal: CheckJournal;
  state: ReturnType<typeof useFormalChecks>;
}) {
  return (
    <>
      {!journal.is_current_snapshot && (
        <p className="notice">
          Вы просматриваете историческую редакцию. Её результаты сохраняются; новые ручные решения
          требуют текущего основания.
        </p>
      )}
      <CheckSummaryPanel journal={journal} state={state} />
      <SignificantChecks journal={journal} state={state} />
      <ManualCoverageRegister journal={journal} open={(id) => state.select({ coverage: id })} />
      <CheckRiskRegister journal={journal} open={(id) => state.select({ riskVerification: id })} />
      <OtherHumanDecisions journal={journal} />
      <FullCheckJournal journal={journal} state={state} />
      <CheckDialogs journal={journal} state={state} />
      <details className="formal-technical">
        <summary>Технические сведения журнала</summary>
        <p>SHA-256 модели: {journal.model_digest}</p>
        <pre>{JSON.stringify(journal.source, null, 2)}</pre>
      </details>
    </>
  );
}

function CheckDialogs({
  journal,
  state,
}: {
  journal: CheckJournal;
  state: ReturnType<typeof useFormalChecks>;
}) {
  const checkId = state.search.get('check');
  const coverageId = state.search.get('coverage');
  const riskId = state.search.get('riskVerification');
  const row = journal.results.find((item) => item.id === checkId);
  const requirement = journal.requirements.find((item) => item.id === coverageId);
  const risk = journal.risks.find((item) => item.id === riskId);
  return (
    <>
      {checkId &&
        (row ? (
          <CheckDetails key={row.id} row={row} close={() => state.select({ check: undefined })} />
        ) : (
          <p role="alert">
            Проверка отсутствует в выбранном отчёте. Историческая запись не подменяется другой.
          </p>
        ))}
      {requirement && (
        <CoverageForm
          key={`${journal.model_digest}:${requirement.id}`}
          journal={journal}
          requirement={requirement}
          close={() => state.select({ coverage: undefined })}
          refresh={state.refresh}
        />
      )}
      {risk && (
        <RiskVerificationForm
          key={`${journal.model_digest}:${risk.id}`}
          journal={journal}
          risk={risk}
          close={() => state.select({ riskVerification: undefined })}
          refresh={state.refresh}
        />
      )}
    </>
  );
}

function ReadNotice({
  query,
  pending,
}: {
  query: {
    isLoading: boolean;
    isError: boolean;
    error: Error | null;
    refetch: () => Promise<unknown>;
  };
  pending: string;
}) {
  if (query.isLoading) return <p role="status">{pending}</p>;
  return query.isError ? (
    <div role="alert" className="notice error-text">
      {formalCheckError(query.error)}{' '}
      <Button variant="outline" onClick={() => void query.refetch()}>
        Повторить
      </Button>
    </div>
  ) : null;
}

function EmptyChecksState({ state }: { state: ReturnType<typeof useFormalChecks> }) {
  return (
    <>
      {state.sources.isSuccess && state.sources.data.length === 0 && !state.source && (
        <section className="formal-card">
          <h2>Проверки ожидают модели</h2>
          <p>Сначала сохраните архитектурный черновик по принятому основанию.</p>
          <TaskLink to="/proposals">Открыть предложения</TaskLink>
        </section>
      )}
    </>
  );
}
