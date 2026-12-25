import { useContext } from 'react';
import { TaskTitle } from '../../shared/api/scope/task-context';
import { Boxes, Check, Layers3, Network } from 'lucide-react';
import { diagramError, latestDiagramSource } from '../../shared/api/resources/diagrams';
import { SelectedModelView } from './selected-model-view';
import { useModelWorkspace } from './model-state';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { revisionLabel } from '../../shared/ui/labels/revision-label';

function canEditDraft({ source, sources }: ReturnType<typeof useModelWorkspace>) {
  const latest = latestDiagramSource(sources.data);
  return (
    source?.kind === 'draft' &&
    latest?.kind === 'draft' &&
    source.digest === latest.digest &&
    source.version === latest.version
  );
}

export function ModelWorkspace() {
  const state = useModelWorkspace();
  const { views, view, data, interactions, source, viewId, search, select, changeView } = state;
  return (
    <section className="workspace-content model-workspace" aria-labelledby="model-title">
      <header className="model-heading">
        <div>
          <h1 id="model-title">Модель и схемы</h1>
          <p className="notice">{useContext(TaskTitle)}</p>
        </div>
      </header>
      <section className="model-panel model-controls" aria-label="Редакция и представление модели">
        <div className="model-selectors">
          <SourcePicker state={state} />
          <QueryNotice query={views} pending="Загружаем виды…" />
          {views.data?.views.length === 1 &&
          views.data.views[0] &&
          views.data.views[0].id === viewId ? (
            <strong>{displayText(views.data.views[0].name)}</strong>
          ) : (
            <div className="model-view-tiles" role="group" aria-label="Представление модели">
              {views.data?.views.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="model-view-tile"
                  aria-pressed={item.id === viewId}
                  onClick={() => changeView(item.id)}
                >
                  <span className="model-view-icon">
                    {data.data?.diagram.views.some((entry) => entry.id === item.id) ? (
                      <Layers3 size={20} aria-hidden="true" />
                    ) : (
                      <Network size={20} aria-hidden="true" />
                    )}
                  </span>
                  <span>
                    <strong>{displayText(item.name)}</strong>{' '}
                    <small>
                      {data.data?.diagram.views.some((entry) => entry.id === item.id)
                        ? 'Каталог данных и направления потоков'
                        : interactions.data?.diagram.views.some((entry) => entry.id === item.id)
                          ? 'Каталог систем и технические вызовы'
                          : 'Общие объекты и связи представления'}
                    </small>
                  </span>
                  {item.id === viewId && <Check size={18} aria-hidden="true" />}
                </button>
              ))}
            </div>
          )}
          {views.data?.views.length === 0 && (
            <div className="model-empty">
              <p>
                В этой редакции нет представлений. Выберите другую редакцию или подготовьте первый
                вид в предложениях.
              </p>
              <TaskLink className="button button-outline" to="/proposals">
                Открыть предложения
              </TaskLink>
            </div>
          )}
        </div>
        <QueryNotice query={view} pending="Открываем схему…" />
        <QueryNotice query={data} pending="Загружаем данные выбранной редакции…" />
        <QueryNotice query={interactions} pending="Загружаем взаимодействия выбранной редакции…" />
        {view.data && (
          <SelectedModelView
            key={`${JSON.stringify(source)}:${viewId}`}
            view={view.data}
            editable={canEditDraft(state)}
            tab={search.get('tab') ?? 'diagram'}
            select={select}
            changeView={changeView}
            data={data.data}
            interactions={interactions.data}
            search={search}
          />
        )}
      </section>
    </section>
  );
}

function SourcePicker({ state }: { state: ReturnType<typeof useModelWorkspace> }) {
  const { sources, pin, requested, source, select } = state;
  const choices = sources.data ?? [];
  const pinned =
    pin && !choices.some((choice) => JSON.stringify(choice.source) === JSON.stringify(source));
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
              select({
                snapshot: event.target.value,
                view: undefined,
                object: undefined,
                data: undefined,
                relation: undefined,
                edge: undefined,
                interaction: undefined,
                interface: undefined,
                system: undefined,
              })
            }
          >
            {pinned && (
              <option value={source ? JSON.stringify(source) : ''}>Закреплённая редакция</option>
            )}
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
