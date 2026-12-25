import { DraftDownloads, ExpectedList } from './draft-downloads';
import { Network } from 'lucide-react';
import type { TaskOverviewData } from '../../shared/api/resources/overview';
import { TaskLink } from '../../shared/ui/navigation/task-link';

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
        <h2 id="overview-artifacts-title">Файлы комплекта</h2>
        {architecture && <span className="overview-count">Черновик</span>}
      </div>
      {architecture && (
        <>
          <div className="artifact-approval">
            <h3>Согласование вне приложения</h3>
            <p>
              Проверьте схемы и реестр решений. Когда обе схемы готовы, передайте ZIP на проверку и
              зафиксируйте решение в своей системе. В архиве сохранится пометка «Черновик».
            </p>
          </div>
          <DraftDownloads title={overview.task.title} version={architecture.draft_version} />
        </>
      )}
      {architecture && drafts.size > 0 ? (
        <details className="export-analysis">
          <summary>Исходные записи анализа · JSON</summary>
          <ExpectedList drafts={drafts} />
        </details>
      ) : (
        !architecture && (
          <>
            <p>
              Чтобы увидеть схемы, завершите анализ документа и примите первый проект в черновик.
            </p>
            <TaskLink
              className="text-link"
              to={overview.selected_analysis ? '/proposals' : '/documents'}
            >
              {overview.selected_analysis ? 'Перейти к проектированию' : 'Добавить документ'}
            </TaskLink>
            <ExpectedList drafts={drafts} />
          </>
        )
      )}
    </section>
  );
}
