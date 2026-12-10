import { Boxes, Check } from 'lucide-react';
import { diagramError, type ModelView } from '../../shared/api/diagrams';
import { useModelWorkspace } from './model-state';
import { TaskLink } from '../../shared/ui/task-link';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/display-text';
import { revisionLabel } from '../../shared/ui/revision-label';
import { DiagramViewer } from '../../shared/ui/diagram-viewer';
import { ObjectDetails } from './object-details';
import { ModelCatalog, ModelRelations } from './model-tables';

export function ModelWorkspace() {
  const state = useModelWorkspace();
  const { views, view, source, viewId, search, select, changeView } = state;
  return (
    <section className="workspace-content model-workspace" aria-labelledby="model-title">
      <header className="model-heading">
        <div>
          <h1 id="model-title">Модель и схемы</h1>
          <p>Общие объекты, связи и представления выбранной редакции.</p>
        </div>
      </header>
      <section className="model-panel model-controls" aria-label="Редакция и представление модели">
        <SourcePicker state={state} />
        <QueryNotice query={views} pending="Загружаем виды…" />
        <div className="model-view-tiles" role="group" aria-label="Представление модели">
          {views.data?.views.map((item) => (
            <button
              key={item.id}
              type="button"
              className="model-view-tile"
              aria-pressed={item.id === viewId}
              onClick={() => changeView(item.id)}
            >
              <strong>{displayText(item.name)}</strong>
              {item.id === viewId && <Check size={18} aria-hidden="true" />}
            </button>
          ))}
        </div>
        {views.data?.views.length === 0 && (
          <p>
            В этой редакции нет представлений. Выберите другую редакцию или подготовьте первый вид в
            предложениях.
          </p>
        )}
      </section>
      <QueryNotice query={view} pending="Строим проекцию выбранного снимка…" />
      {view.data && (
        <SelectedView
          key={`${JSON.stringify(source)}:${viewId}`}
          view={view.data}
          tab={search.get('tab') ?? 'diagram'}
          objectId={search.get('object')}
          select={select}
          changeView={changeView}
        />
      )}
    </section>
  );
}

function SourcePicker({ state }: { state: ReturnType<typeof useModelWorkspace> }) {
  const { sources, pin, requested, source, select } = state;
  const choices = sources.data ?? [];
  const pinned = pin && !choices.some((choice) => JSON.stringify(choice.source) === pin);
  return (
    <>
      <QueryNotice query={sources} pending="Загружаем редакции…" />
      <EmptySourceState ready={sources.isSuccess} count={choices.length} requested={requested} />
      {choices.length > 0 && (
        <label className="model-revision">
          Редакция
          <select
            value={source ? JSON.stringify(source) : ''}
            onChange={(event) =>
              select({ snapshot: event.target.value, view: undefined, object: undefined })
            }
          >
            {pinned && <option value={pin}>Закреплённая редакция</option>}
            {choices.map((choice) => (
              <option key={JSON.stringify(choice.source)} value={JSON.stringify(choice.source)}>
                {choice.source.kind === 'git'
                  ? revisionLabel(choice.label, choice.source.sha)
                  : choice.label}
              </option>
            ))}
          </select>
        </label>
      )}
      <PinnedSourceError
        ready={sources.isSuccess}
        requested={requested}
        found={source !== undefined}
      />
    </>
  );
}

function PinnedSourceError({
  ready,
  requested,
  found,
}: {
  ready: boolean;
  requested: boolean;
  found: boolean;
}) {
  return ready && requested && !found ? (
    <p role="alert">
      Некорректная ссылка на редакцию или снимок недоступен. Выберите доступный снимок.
    </p>
  ) : null;
}

function QueryNotice({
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
  if (query.isError && query.error)
    return (
      <ReadError
        error={query.error}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  return null;
}

function EmptySourceState({
  ready,
  count,
  requested,
}: {
  ready: boolean;
  count: number;
  requested: boolean;
}) {
  return ready && count === 0 && !requested ? <EmptyModel /> : null;
}

function EmptyModel() {
  return (
    <div className="model-empty">
      <Boxes size={30} aria-hidden="true" />
      <h3>Модель пока не подготовлена</h3>
      <p>Импортируйте принятый анализ и подготовьте первый вид в разделе предложений.</p>
      <TaskLink className="button button-outline" to="/proposals">
        Открыть предложения
      </TaskLink>
    </div>
  );
}

function ReadError({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div className="notice error-text" role="alert">
      {diagramError(error)}{' '}
      <Button variant="outline" onClick={retry}>
        Повторить
      </Button>
    </div>
  );
}

function SelectedView({
  view,
  tab,
  objectId,
  select,
  changeView,
}: {
  view: ModelView;
  tab: string;
  objectId: string | null;
  select: (values: Record<string, string | undefined>) => void;
  changeView: (id: string, object?: string) => void;
}) {
  const openObject = (id: string) => select({ object: id });
  const image = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(view.svg)}`;
  const source = `data:text/plain;charset=utf-8,${encodeURIComponent(view.projection.puml)}`;
  const object = view.objects.find((item) => item.object.id === objectId);
  return (
    <section className="model-panel" aria-label={view.projection.view_name}>
      <ViewHeading tab={tab} name={view.projection.view_name} />
      <nav className="model-tabs" aria-label="Содержимое представления">
        {[
          ['diagram', 'Диаграмма'],
          ['matrix', 'Матрица связей'],
          ['catalog', 'Каталог объектов'],
        ].map(([id, label]) => (
          <Button
            key={id}
            variant={tab === id ? 'default' : 'ghost'}
            aria-current={tab === id ? 'page' : undefined}
            onClick={() => select({ tab: id })}
          >
            {label}
          </Button>
        ))}
      </nav>
      {tab === 'diagram' && (
        <DiagramViewer
          title={view.projection.view_name}
          src={image}
          puml={view.projection.puml}
          svgHref={image}
          pumlHref={source}
        />
      )}
      {tab === 'matrix' && <ModelRelations view={view} openObject={openObject} />}
      {tab === 'catalog' && <ModelCatalog view={view} openObject={openObject} />}
      {tab === 'diagram' && <ModelCatalog view={view} openObject={openObject} compact />}
      {view.references.length > 0 && (
        <section className="model-includes" aria-label="Переходы Include">
          <h3>Связанные представления</h3>
          {view.references.map((reference) => (
            <Button
              key={`${reference.direction}:${reference.reference_id}`}
              variant="outline"
              onClick={() => changeView(reference.view_id)}
            >
              {reference.direction === 'include' ? 'Содержит → ' : 'Включено в → '}
              {reference.view_name}
            </Button>
          ))}
        </section>
      )}
      <details className="model-provenance">
        <summary>Снимок и профиль проекции</summary>
        <p>{view.revision_label}</p>
        {view.source.kind === 'git' && <p>Git SHA: {view.source.sha}</p>}
        <p>SHA-256 модели: {view.model_digest}</p>
        <p>SHA-256 SVG: {view.svg_digest}</p>
        <p>Вид: {view.projection.view_id}</p>
        <p>
          Профиль: {view.projection.profile}. Автоматическая компоновка; координаты модели не
          редактируются.
        </p>
      </details>
      {object && (
        <ObjectDetails
          entry={object}
          close={() => select({ object: undefined })}
          changeView={changeView}
          objectName={(id) =>
            view.objects.find((entry) => entry.object.id === id)?.object.name ?? 'Связанный объект'
          }
        />
      )}
      {objectId && !object && (
        <p role="alert">Объект отсутствует в выбранном виде этой редакции.</p>
      )}
    </section>
  );
}

function ViewHeading({ tab, name }: { tab: string; name: string }) {
  return tab === 'diagram' ? null : <h2>{name}</h2>;
}
