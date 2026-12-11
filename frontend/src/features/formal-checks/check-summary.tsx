import type { CheckJournal, CheckRun } from '../../shared/api/resources/formal-checks';
import { checkDate, checkRunName } from './check-format';
import { CheckRunActions } from './check-run-actions';
import type { useFormalChecks } from './check-state';

export function CheckSummaryPanel({
  journal,
  state,
}: {
  journal: CheckJournal;
  state: ReturnType<typeof useFormalChecks>;
}) {
  const run = journal.selected_run ?? journal.latest_run;
  const counts = [
    ['passed', 'Пройдено', journal.summary.passed],
    ['violation', 'Нарушения', journal.summary.violations],
    ['not_applicable', 'Не применимо', journal.summary.not_applicable],
    ['not_checked', 'Не проверено', journal.summary.not_checked],
  ] as const;
  return (
    <section className="formal-card" aria-labelledby="formal-summary-title">
      <div className="formal-card-heading">
        <div>
          <h2 id="formal-summary-title">Проверка выбранной редакции</h2>
          <p className="formal-muted">
            <span className="formal-artifact">A-07</span>
            {run ? checkRunName(run.status) : 'Ожидает запуска'}
          </p>
        </div>
        <CheckRunActions source={journal.source} run={run} started={state.started} />
      </div>
      <CheckRunMetadata run={run} />
      <CheckPlanNotice required={journal.run_required} queued={run?.status === 'queued'} />
      <div className="formal-summary-grid" aria-label="Сводка формальных результатов">
        {counts.map(([outcome, name, count]) => (
          <button
            className="formal-summary-item"
            key={outcome}
            type="button"
            onClick={() => state.select({ outcome, category: 'all', journal: '1' })}
          >
            <strong>{count}</strong>
            <span>{name}</span>
          </button>
        ))}
      </div>
      <SummaryFlags summary={journal.summary} />
      <p className="formal-muted">
        Формальная проверка и ручное подтверждение сохраняются отдельно. Независимое смысловое ревью
        не проводилось. Результаты не являются согласованием архитектуры.
      </p>
    </section>
  );
}

function CheckRunMetadata({ run }: { run: CheckRun | null }) {
  return (
    <>
      {run && (
        <p className="formal-muted">
          {run.trigger === 'publication' ? 'После публикации' : 'По команде архитектора'} ·{' '}
          {checkDate(run.created_at)} · {run.actor_name}
        </p>
      )}
      {run?.status === 'queued' && (
        <p role="status">Запуск сохранён. Ожидаем результаты формальных проверок этой редакции.</p>
      )}
      {run?.status === 'failed' && (
        <p role="alert" className="error-text">
          Проверка не завершена. Невыполненные условия остаются непроверенными; повторите запуск
          после устранения причины.
        </p>
      )}
    </>
  );
}

function SummaryFlags({ summary }: { summary: CheckJournal['summary'] }) {
  return (
    <>
      <div className="formal-actions">
        {summary.blocking > 0 && (
          <span className="formal-status formal-status-danger">
            Обязательных условий с замечаниями: {summary.blocking}
          </span>
        )}
        {summary.stale > 0 && (
          <span className="formal-status formal-status-warning">
            Устаревших результатов: {summary.stale}
          </span>
        )}
        {summary.needs_manual > 0 && (
          <span className="formal-status formal-status-warning">
            Нужно ручное покрытие: {summary.needs_manual}
          </span>
        )}
      </div>
    </>
  );
}

function CheckPlanNotice({ required, queued }: { required: boolean; queued: boolean }) {
  if (!required) return null;
  return (
    <p className="notice" role="status">
      {queued
        ? 'Для плана этой редакции ещё нет полных результатов. Новый запуск сохранён; дождитесь его завершения.'
        : 'Полный результат для плана этой редакции ещё не получен. Запустите формальные проверки.'}
    </p>
  );
}
