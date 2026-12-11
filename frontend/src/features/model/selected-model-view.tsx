import type { ModelView } from '../../shared/api/resources/diagrams';
import type { DataFlowRow, ModelData } from '../../shared/api/resources/model-data';
import { Button } from '../../shared/ui/button';
import { DiagramViewer } from '../../shared/ui/diagrams/diagram-viewer';
import { ObjectDetails } from './object-details';
import { ModelCatalog, ModelRelations } from './model-tables';
import { DataCatalog, FlowMatrix } from './data-tables';
import { DataDetails } from './data-details';
import { selectedFlowImage } from './selected-flow';
import { SelectedFlow, DataViewActions } from './data-view-actions';
import { isInteractionView } from './model-format';

type Selection = (values: Record<string, string | undefined>) => void;
type ViewProps = {
  view: ModelView;
  tab: string;
  select: Selection;
  changeView: (id: string, object?: string) => void;
  data: ModelData | undefined;
  search: URLSearchParams;
};
type ContentProps = ViewProps & { showFlow: (flow: DataFlowRow) => void };

export function SelectedModelView(props: ViewProps) {
  const { view, select } = props;
  const data = props.data;
  const showFlow = (flow: DataFlowRow) => {
    const usage =
      flow.usages.find((item) => item.view_id === view.projection.view_id) ?? flow.usages[0];
    if (usage)
      select({
        view: usage.view_id,
        tab: 'diagram',
        edge: flow.id,
        data: undefined,
        relation: undefined,
        object: undefined,
      });
  };
  return (
    <section className="model-panel" aria-label={view.projection.view_name}>
      <h2>{view.projection.view_name}</h2>
      <ViewTabs tab={props.tab} select={select} />
      <CatalogAccess {...props} />
      <ViewContent {...props} data={data} showFlow={showFlow} />
      {props.data && <DataViewActions data={props.data} view={view} />}
      <ViewReferences view={view} changeView={props.changeView} />
      <ViewProvenance view={view} />
      <ObjectDialog {...props} />
      {data && <DataDialog {...props} data={data} showFlow={showFlow} />}
    </section>
  );
}

function ViewTabs({ tab, select }: { tab: string; select: Selection }) {
  return (
    <nav className="model-tabs" aria-label="Содержимое представления">
      {[
        ['diagram', 'Диаграмма'],
        ['matrix', 'Матрица связей'],
        ['catalog', 'Каталог объектов'],
      ].map(([id, label]) => (
        <Button
          key={id}
          variant="ghost"
          aria-current={tab === id ? 'page' : undefined}
          onClick={() => select({ tab: id })}
        >
          {label}
        </Button>
      ))}
    </nav>
  );
}

function ViewContent(props: ContentProps) {
  const { view, data, tab, select, showFlow } = props;
  const openObject = (id: string) => select({ object: id });
  if (tab === 'diagram')
    return (
      <>
        <ViewDiagram {...props} />
        <ModelCatalog view={view} openObject={openObject} compact />
      </>
    );
  if (showsDataTable(props)) {
    if (!data) return null;
    const open = (kind: 'data' | 'flow', id: string) =>
      select({ [kind === 'data' ? 'data' : 'relation']: id });
    return tab === 'matrix' ? (
      <FlowMatrix data={data} open={open} showFlow={showFlow} />
    ) : (
      <DataCatalog data={data} open={open} showFlow={showFlow} />
    );
  }
  return tab === 'matrix' ? (
    <ModelRelations view={view} openObject={openObject} />
  ) : (
    <ModelCatalog view={view} openObject={openObject} />
  );
}

function showsDataTable({ data, view, tab, search }: ViewProps): boolean {
  if (!data || data.data_sets.length + data.flows.length === 0) return false;
  return !isInteractionView(view) || (tab === 'catalog' && search.get('catalog') === 'data');
}

function CatalogAccess({ data, view, tab, search, select }: ViewProps) {
  if (tab !== 'catalog' || !data?.data_sets.length || !isInteractionView(view)) return null;
  const selected = search.get('catalog') === 'data';
  return (
    <div className="data-catalog-access">
      <Button variant="outline" onClick={() => select({ catalog: selected ? undefined : 'data' })}>
        {selected ? 'Каталог объектов этого вида' : 'Каталог данных выбранной редакции'}
      </Button>
    </div>
  );
}

function ViewDiagram({ view, data, search, select }: ViewProps) {
  const selected = selectedFlowImage(view, search.get('edge'));
  const flowView = data?.diagram.views.some((item) => item.id === view.projection.view_id);
  return (
    <>
      {data && flowView && (
        <>
          <div className="data-table-heading">
            <span className="data-artifact">A-03</span>
            <p>Стрелки показывают направление передачи данных.</p>
          </div>
          <SelectedFlow
            data={data}
            edgeId={search.get('edge')}
            highlighted={selected.highlighted}
            clear={() => select({ edge: undefined })}
          />
        </>
      )}
      <DiagramViewer
        title={view.projection.view_name}
        src={svgImage(selected.svg)}
        puml={view.projection.puml}
        svgHref={svgImage(view.svg)}
        pumlHref={`data:text/plain;charset=utf-8,${encodeURIComponent(view.projection.puml)}`}
        focusPoint={selected.focusPoint}
      />
    </>
  );
}

function svgImage(svg: string) {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function ObjectDialog({ view, search, select, changeView }: ViewProps) {
  const id = search.get('object');
  if (!id) return null;
  const object = view.objects.find((item) => item.object.id === id);
  if (!object) return <p role="alert">Объект отсутствует в выбранном виде этой редакции.</p>;
  return (
    <ObjectDetails
      entry={object}
      close={() => select({ object: undefined })}
      changeView={changeView}
      objectName={(id) =>
        view.objects.find((entry) => entry.object.id === id)?.object.name ?? 'Связанный объект'
      }
    />
  );
}

function DataDialog({ data, view, search, select, showFlow }: ContentProps & { data: ModelData }) {
  const dataId = search.get('data');
  const relationId = search.get('relation');
  if (!dataId && !relationId) return null;
  const selected = dataId
    ? { kind: 'data' as const, id: dataId }
    : { kind: 'flow' as const, id: relationId! };
  return (
    <DataDetails
      data={data}
      selected={selected}
      viewId={view.projection.view_id}
      close={() => select({ data: undefined, relation: undefined })}
      showFlow={showFlow}
    />
  );
}

function ViewReferences({ view, changeView }: Pick<ViewProps, 'view' | 'changeView'>) {
  if (view.references.length === 0) return null;
  return (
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
  );
}

function ViewProvenance({ view }: Pick<ViewProps, 'view'>) {
  return (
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
  );
}
