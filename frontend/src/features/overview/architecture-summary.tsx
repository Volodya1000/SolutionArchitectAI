import { Network } from 'lucide-react';
import type { TaskOverviewData } from '../../shared/api/overview';
import { TaskLink } from '../../shared/ui/task-link';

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
            Рабочий черновик · версия {architecture.draft_version}
          </p>
          {!architecture.valid && (
            <p className="overview-warning">Структура рабочего черновика не прошла проверку.</p>
          )}
          {!architecture.selected_analysis_matches && (
            <p className="overview-warning">
              Модель основана на другом анализе или цикле. Её виды не подтверждают результат
              выбранного анализа.
            </p>
          )}
          <dl className="overview-model-metadata">
            <dt>Последняя корректная версия</dt>
            <dd>{architecture.last_valid_version ?? 'Нет'}</dd>
            <dt>Цикл основания</dt>
            <dd>{architecture.cycle ?? 'Не задан'}</dd>
          </dl>
          {architecture.views.length > 0 ? (
            <ul className="overview-view-list">
              {architecture.views.map((view) => (
                <li key={view.id}>
                  <TaskLink className="text-link" to={view.href}>
                    {view.name}
                  </TaskLink>
                  <span className="overview-description">{view.kind}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="overview-description">В сохранённой модели пока нет видов.</p>
          )}
          {architecture.has_more_views && (
            <p className="overview-description">
              Показаны первые {architecture.views.length} из {architecture.views_count} видов.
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
          {architecture?.ready_artifacts_count ?? 0} из 7 готово
        </span>
      </div>
      <p className="overview-description">
        Ожидаются семь видов результатов. Экспорт итогового согласованного комплекта пока
        недоступен.
      </p>
      <ul className="overview-artifact-list">
        {expectedArtifacts.map(([id, name]) => (
          <li key={id}>
            <span className="overview-artifact-code">{id}</span>
            <span>{name}</span>
            <span className="overview-artifact-status">Итоговый файл не готов</span>
          </li>
        ))}
      </ul>
      {architecture && architecture.available_artifacts.length > 0 && (
        <div className="overview-intermediate-artifacts">
          <h3>Сохранённые промежуточные данные</h3>
          <p className="overview-description">
            JSON-проекции основания рабочего черновика. Они доступны для проверки и не являются
            готовым итоговым комплектом.
          </p>
          <div className="overview-artifact-links">
            {architecture.available_artifacts.map((artifact) => (
              <a key={artifact.artifact} className="text-link" href={artifact.href}>
                Открыть {artifact.artifact} (JSON)
              </a>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
