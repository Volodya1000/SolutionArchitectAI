import { CheckSummary } from '../../shared/ui/labels/check-summary';
import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import { readTaskOverview, type TaskOverviewData } from '../../shared/api/resources/overview';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { ArchitectureSummary, ExpectedArtifacts } from './architecture-summary';
import { Attention } from './attention';
import blueprint from './blueprint.svg';
import { DesignProgress } from './design-progress';
import { useReadyProposal } from './use-ready-proposal';
import { NextAction } from './next-action';
import { OverviewMetrics } from './overview-metrics';

export function TaskOverview() {
  const { key, taskId } = useTaskScope();
  const overviewKey = taskKeys(key).overview();
  const [search] = useSearchParams();
  const requestedRun = search.get('run') ?? undefined;
  const query = useQuery({
    queryKey: [...overviewKey, requestedRun ?? null],
    queryFn: () => readTaskOverview(requestedRun, taskId),
    staleTime: 0,
    refetchInterval: (current) =>
      activeAnalysis(current.state.data?.selected_analysis) ? 2000 : false,
  });
  const { artifactsOnly, location } = useOverviewLocation(!!query.data);
  return (
    <div className="workspace-content task-overview">
      <OverviewHeading
        artifactsOnly={artifactsOnly}
        search={location.search}
        overview={query.data}
      />
      {query.isPending && <p role="status">Загружаем обзор задачи…</p>}
      {query.isError && (
        <>
          {query.data && (
            <p className="notice">Не удалось обновить обзор. Показаны прежние данные.</p>
          )}
          <QueryError error={query.error} retry={() => void query.refetch()} />
          {!query.data && (
            <Link className="text-link" to="/documents">
              Открыть документы задачи
            </Link>
          )}
        </>
      )}
      {query.data &&
        (artifactsOnly ? (
          <ExpectedArtifacts overview={query.data} />
        ) : (
          <OverviewContent overview={query.data} />
        ))}
    </div>
  );
}

function useOverviewLocation(loaded: boolean) {
  const location = useLocation();
  const artifactsOnly =
    location.pathname.endsWith('/artifacts') || location.hash === '#overview-artifacts';
  useEffect(() => {
    if (!loaded || (!artifactsOnly && !location.hash)) return;
    const target = document.getElementById(
      artifactsOnly ? 'overview-artifacts' : location.hash.slice(1),
    );
    if (!artifactsOnly) target?.scrollIntoView({ block: 'start' });
    target?.focus({ preventScroll: true });
  }, [location.hash, artifactsOnly, loaded]);
  return { location, artifactsOnly };
}

function activeStatus(status: string | undefined): boolean {
  return status === 'queued' || status === 'running' || status === 'cancelling';
}

function OverviewHeading({
  artifactsOnly,
  search,
  overview,
}: {
  artifactsOnly: boolean;
  search: string;
  overview: TaskOverviewData | undefined;
}) {
  return (
    <div className="overview-heading">
      <h1>{artifactsOnly ? 'Итоговые артефакты' : 'Обзор проектирования'}</h1>
      {artifactsOnly ? (
        <Link className="text-link" to={`/${search}`}>
          Вернуться к обзору
        </Link>
      ) : (
        overview && <AnalysisPicker overview={overview} />
      )}
    </div>
  );
}

function activeAnalysis(run: TaskOverviewData['selected_analysis'] | undefined): boolean {
  return activeStatus(run?.status) || (run?.status === 'waiting_input' && run.resume_pending);
}

function OverviewContent({ overview }: { overview: TaskOverviewData }) {
  const pending = useReadyProposal(overview);

  return (
    <>
      <section className="overview-hero" aria-labelledby="overview-task-title">
        <img src={blueprint} alt="" className="overview-hero-art" />
        <div className="overview-hero-copy">
          <p className="overview-stage-label">
            {overview.architecture
              ? `Рабочий черновик №${overview.architecture.draft_version}`
              : 'Подготовка требований'}
          </p>
          <h2 id="overview-task-title">{overview.task.title}</h2>
          <p>
            {overview.selected_analysis?.analysis_scope ||
              (overview.selected_analysis
                ? `Анализ от ${new Date(overview.selected_analysis.created_at).toLocaleDateString('ru-RU')} · ${overview.selected_analysis.model}`
                : overview.next_action.kind === 'view_documents'
                  ? 'Просмотрите доступные исходные документы задачи.'
                  : 'Добавьте исходные бизнес-требования и выберите документы для анализа.')}
          </p>
        </div>
      </section>
      <Shortcuts overview={overview} />
      <NextAction overview={overview} pending={pending} />
      <OverviewMetrics metrics={overview.metrics} />
      {overview.architecture && <CheckSummary />}
      <div className="overview-columns">
        <DesignProgress overview={overview} proposal={pending ? pending.proposal_id : undefined} />
        <div className="overview-stack">
          <Attention overview={overview} />
          <ArchitectureSummary overview={overview} />
        </div>
      </div>
    </>
  );
}

function Shortcuts({ overview }: { overview: TaskOverviewData }) {
  const { search } = useLocation();
  const model = overview.architecture;
  return (
    <div className="artifact-shortcuts">
      {model?.valid && model.views.length > 0 && (
        <Link className="button button-primary" to={`/model?draft=${model.draft_version}`}>
          Открыть схемы
        </Link>
      )}
      <Link className="button button-outline" to={`/artifacts${search}`}>
        Посмотреть артефакты
      </Link>
    </div>
  );
}

function AnalysisPicker({ overview }: { overview: TaskOverviewData }) {
  const [, setSearch] = useSearchParams();
  const selected = overview.selected_analysis;
  if (!selected) return null;
  const listed = overview.analyses.items.some((run) => run.id === selected.id);
  return (
    <div className="overview-analysis-context">
      <label className="overview-analysis-picker">
        Выбранный анализ
        <select
          value={selected.id}
          onChange={(event) => void setSearch({ run: event.target.value })}
        >
          {!listed && (
            <option value={selected.id}>
              Анализ от {new Date(selected.created_at).toLocaleString('ru-RU')} · {selected.model}
            </option>
          )}
          {overview.analyses.items.map((run) => (
            <option key={run.id} value={run.id}>
              {new Date(run.created_at).toLocaleString('ru-RU')} · {run.model}
            </option>
          ))}
        </select>
      </label>
      <div className="overview-analysis-state">
        <span>
          {analysisStatus(
            selected.status,
            selected.resume_pending && selected.blocking_questions_count === 0,
          )}{' '}
          {selected.cycle > 0 && ` · Уточнение №${selected.cycle + 1}`}
        </span>
        {overview.links.analysis && (
          <Link className="text-link" to={overview.links.analysis}>
            Открыть анализ
          </Link>
        )}
        {overview.analyses.has_more && (
          <Link className="text-link" to="/requirements">
            Вся история анализов
          </Link>
        )}
      </div>
    </div>
  );
}

function analysisStatus(status: string, resumePending = false): string {
  if (status === 'waiting_input' && resumePending) return 'Продолжение в очереди';
  const statuses: Readonly<Record<string, string>> = {
    queued: 'В очереди',
    running: 'Выполняется',
    waiting_input: 'Ожидает решения',
    completed: 'Завершён',
    failed: 'Ошибка анализа',
    cancelled: 'Отменён',
    cancelling: 'Отменяется',
  };
  return statuses[status] ?? 'Состояние неизвестно';
}
