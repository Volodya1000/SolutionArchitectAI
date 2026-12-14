import { Network } from 'lucide-react';
import type { TaskOverviewData } from '../../shared/api/resources/overview';
import { TaskLink } from '../../shared/ui/navigation/task-link';

const expectedArtifacts = [
  ['A-01', 'Реестр требований и уточнений'],
  ['A-02', 'Каталог данных и матрица потоков'],
  ['A-03', 'Диаграмма потоков данных'],
  ['A-04', 'Каталог систем и матрица интеграций'],
  ['A-05', 'Диаграмма межсистемных взаимодействий'],
  ['A-06', 'Структурированная архитектурная модель'],
  ['A-07', 'Реестр решений и отчёт проверок'],
] as const;

export function ArchitectureSummary({ overview }: { overview: TaskOverviewData }) {
  const architecture = overview.architecture;
  return (
    <section
      className="overview-card overview-anchor"
      id="overview-architecture"
      tabIndex={-1}
      aria-labelledby="overview-architecture-title"
    >
      <div className="overview-card-heading">
        <h2 id="overview-architecture-title">Состояние архитектуры</h2>
        <Network size={18} aria-hidden="true" />
      </div>
      {architecture ? (
        <>
          <p className="overview-description">
            Черновик №{architecture.draft_version}
            {architecture.cycle !== null && ` · цикл анализа ${architecture.cycle + 1}`}
          </p>
          {!architecture.valid && (
            <p className="overview-warning">
              Схемы недоступны. Структура рабочего черновика не прошла проверку.
            </p>
          )}
          {!architecture.selected_analysis_matches && (
            <p className="overview-warning">
              Модель основана на другом анализе или цикле. Её схемы не подтверждают результат
              выбранного анализа.
            </p>
          )}
          {!architecture.valid && architecture.last_valid_version !== null && (
            <p className="overview-description">
              Последняя корректная версия — №{architecture.last_valid_version}.
            </p>
          )}
          {architecture.views.length > 0 ? (
            <ul className="overview-view-list">
              {architecture.views.map((view) => (
                <li key={view.id}>
                  <TaskLink className="text-link" to={view.href}>
                    {view.name}
                  </TaskLink>
                </li>
              ))}
            </ul>
          ) : architecture.valid ? (
            <p className="overview-description">В сохранённой модели пока нет схем.</p>
          ) : null}
          {architecture.has_more_views && (
            <p className="overview-description">
              Показаны первые {architecture.views.length} из {architecture.views_count} схем.
            </p>
          )}
        </>
      ) : (
        <p className="overview-description">
          Сохранённой архитектурной модели пока нет. Результат анализа ещё не импортирован в рабочий
          черновик.
        </p>
      )}
    </section>
  );
}

export function ExpectedArtifacts({ overview }: { overview: TaskOverviewData }) {
  const architecture = overview.architecture;
  const drafts = new Map<string, string>(
    architecture?.available_artifacts.map((artifact) => [artifact.artifact, artifact.href]),
  );
  return (
    <section
      className="overview-card overview-artifacts overview-anchor"
      id="overview-artifacts"
      tabIndex={-1}
      aria-labelledby="overview-artifacts-title"
    >
      <div className="overview-card-heading">
        <h2 id="overview-artifacts-title">Результаты проектирования</h2>
        <span className="overview-count">
          {architecture?.ready_artifacts_count ?? 0} из 7 согласовано
        </span>
      </div>
      <p className="overview-description">
        Считаются только согласованные артефакты. Наличие рабочего черновика не означает
        согласования комплекта.
      </p>
      {drafts.size > 0 && (
        <p className="overview-description">Для просмотра доступны файлы рабочего черновика.</p>
      )}
      <ul className="overview-artifact-list" aria-label="Состав итогового комплекта">
        {expectedArtifacts.map(([id, name]) => (
          <li key={id}>
            <span className="overview-artifact-code">{id}</span>
            <span>{name}</span>
            {drafts.has(id) && (
              <a className="text-link" href={drafts.get(id)} aria-label={`Открыть ${id} (JSON)`}>
                Открыть JSON
              </a>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
