import type { ModelView } from '../../shared/api/resources/diagrams';
import type { DataFlowRow, ModelData } from '../../shared/api/resources/model-data';
import type {
  InteractionRow,
  ModelInteractions,
} from '../../shared/api/resources/model-interactions';
import { ModelFacts } from './model-facts';
import { ArchitectureDialogue } from '../proposals';
import { Button } from '../../shared/ui/button';
import { DiagramDiagnostics } from '../../shared/ui/diagrams/diagram-diagnostics';
import { DiagramViewer } from '../../shared/ui/diagrams/diagram-viewer';
import { ObjectDetails } from './object-details';
import { ModelCatalog, ModelRelations } from './model-tables';
import { DataCatalog, FlowMatrix } from './data-tables';
import { DataDetails } from './data-details';
import { selectedFlowImage } from './selected-flow';
import { SelectedFlow, DataViewActions } from './data-view-actions';
import { isInteractionView } from './model-format';
import {
  InteractionCatalog,
  InteractionMatrix,
  type InteractionSelection,
} from './interaction-tables';
import { InteractionDetails } from './interaction-details';
import { InteractionViewActions, SelectedInteraction } from './interaction-actions';

type Selection = (values: Record<string, string | undefined>) => void;
type ViewProps = {
  view: ModelView;
  editable: boolean;
  tab: string;
  select: Selection;
  changeView: (id: string, object?: string) => void;
  data: ModelData | undefined;
  interactions: ModelInteractions | undefined;
  search: URLSearchParams;
};
type ContentProps = ViewProps & {
  showFlow: (flow: DataFlowRow) => void;
  showInteraction: (row: InteractionRow) => void;
};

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
        interaction: undefined,
        interface: undefined,
        system: undefined,
        section: 'data',
      });
  };
  const showInteraction = (row: InteractionRow) => {
    const usage =
      row.usages.find((item) => item.view_id === view.projection.view_id) ?? row.usages[0];
    if (usage)
      select({
        view: usage.view_id,
        tab: 'diagram',
        section: 'interactions',
        edge: row.id,
        interaction: undefined,
        interface: undefined,
        system: undefined,
        data: undefined,
        relation: undefined,
        object: undefined,
      });
  };
  const content = { ...props, showFlow, showInteraction };
  return (
    <ModelFacts.Provider value={view}>
      <section className="model-selected-view" aria-label={view.projection.view_name}>
        <h2 className="sr-only">{view.projection.view_name}</h2>
        <div className="model-content-controls">
          <ArtifactAccess {...props} />
          <ViewTabs tab={props.tab} select={select} />
        </div>
        <CatalogAccess {...props} />
        <ViewContent {...content} />
        {showsInteractions(props) && props.interactions ? (
          <InteractionViewActions interactions={props.interactions} view={view} />
        ) : !showsInteractions(props) ? (
          props.data && <DataViewActions data={props.data} view={view} />
        ) : null}
        {view.source.kind === 'draft' && view.requirements.length > 0 && (
          <ArchitectureDialogue
            view={view}
            calls={showsInteractions(props)}
            selected={props.search.get('edge') ?? props.search.get('object')}
          />
        )}
        <ViewReferences view={view} changeView={props.changeView} />
        <ViewProvenance view={view} />
        <ObjectDialog {...props} />
        {data && <DataDialog {...content} data={data} />}
        {props.interactions && <InteractionDialog {...content} interactions={props.interactions} />}
      </section>
    </ModelFacts.Provider>
  );
}

function ViewTabs({ tab, select }: { tab: string; select: Selection }) {
  return (
    <nav className="model-tabs" aria-label="Как показать">
      <span className="model-choice-label">Как показать</span>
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
  if (showsInteractions(props)) return <InteractionContent {...props} />;
  if (showsDataTable(props)) {
    if (!data) return null;
    const open = (kind: 'data' | 'flow', id: string) =>
      select({ [kind === 'data' ? 'data' : 'relation']: id });
    return tab === 'matrix' ? (
      <FlowMatrix
        data={data}
        open={open}
        showFlow={showFlow}
        showInteraction={(id) => openRelatedInteraction(select, id)}
      />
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

function InteractionContent(props: ContentProps) {
  if (!props.interactions) return null;
  const open = (kind: InteractionSelection, id: string) =>
    props.select({
      interaction: undefined,
      interface: undefined,
      system: undefined,
      data: undefined,
      relation: undefined,
      object: undefined,
      [kind]: id,
    });
  const table = {
    interactions: props.interactions,
    open,
    showFlow: props.showFlow,
    showInteraction: props.showInteraction,
  };
  return props.tab === 'matrix' ? (
    <InteractionMatrix {...table} editable={props.editable} />
  ) : (
    <InteractionCatalog {...table} />
  );
}

function showsInteractions({ view, search }: ViewProps): boolean {
  if (search.get('section')) return search.get('section') === 'interactions';
  return isInteractionView(view);
}

function ArtifactAccess(props: ViewProps) {
  if (!props.interactions) return null;
  const callViews = props.interactions.diagram.views;
  const separateViews = props.data?.diagram.views.some((dataView) =>
    callViews.some((callView) => callView.id !== dataView.id),
  );
  if (separateViews && !callViews.some((c) => props.data?.diagram.views.some((d) => d.id === c.id)))
    return null;
  const selected = showsInteractions(props);
  const choose = (section: 'data' | 'interactions') => {
    const views =
      section === 'interactions' ? props.interactions?.diagram.views : props.data?.diagram.views;
    const current = views?.find((item) => item.id === props.view.projection.view_id) ?? views?.[0];
    props.select({
      section,
      view: current?.id ?? props.view.projection.view_id,
      edge: undefined,
      interaction: undefined,
      interface: undefined,
      system: undefined,
      data: undefined,
      relation: undefined,
      object: undefined,
      catalog: undefined,
    });
  };
  return (
    <div className="model-artifact-access" role="group" aria-label="Что показать">
      <span className="model-choice-label">Что показать</span>
      <Button variant="outline" aria-pressed={!selected} onClick={() => choose('data')}>
        Данные и потоки
      </Button>
      <Button variant="outline" aria-pressed={selected} onClick={() => choose('interactions')}>
        Системы и вызовы
      </Button>
    </div>
  );
}

function showsDataTable({ data, view, tab, search }: ViewProps): boolean {
  if (!data || data.data_sets.length + data.flows.length === 0) return false;
  if (search.get('section') === 'data') return true;
  return !isInteractionView(view) || (tab === 'catalog' && search.get('catalog') === 'data');
}

function CatalogAccess(props: ViewProps) {
  const { data, view, tab, search, select } = props;
  if (showsInteractions(props)) return null;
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

function ViewDiagram(props: ContentProps) {
  const { view, interactions, search } = props;
  const selected = selectedFlowImage(view, search.get('edge'));
  const calls = showsInteractions(props);
  if (calls && !interactions?.diagram.views.some((item) => item.id === view.projection.view_id))
    return (
      <p className="interaction-direction-note">
        В этом представлении выбранной редакции ещё нет схемы взаимодействий. Откройте матрицу
        вызовов или подготовьте предложение по принятому основанию.
      </p>
    );
  return (
    <>
      <DiagramSelection {...props} highlighted={selected.highlighted} />
      <DirectionLegend view={view} />
      <DiagramViewer
        title={view.projection.view_name}
        src={svgImage(selected.svg)}
        puml={view.projection.puml}
        svgHref={svgImage(view.svg)}
        pumlHref={`data:text/plain;charset=utf-8,${encodeURIComponent(view.projection.puml)}`}
        focusPoint={selected.focusPoint}
        help={<DiagramMeaning view={view} />}
      />
    </>
  );
}

function DiagramSelection(props: ContentProps & { highlighted: boolean }) {
  const { view, data, interactions, search, select, showFlow, highlighted } = props;
  const calls = showsInteractions(props);
  const flowView = data?.diagram.views.some((item) => item.id === view.projection.view_id);
  return (
    <>
      {calls && interactions && (
        <>
          <SelectedInteraction
            interactions={interactions}
            edgeId={search.get('edge')}
            highlighted={highlighted}
            clear={() => select({ edge: undefined })}
            open={(row) => select({ interaction: row.id })}
            showFlow={showFlow}
          />
        </>
      )}
      {!calls && data && flowView && (
        <>
          <SelectedFlow
            data={data}
            edgeId={search.get('edge')}
            highlighted={highlighted}
            clear={() => select({ edge: undefined })}
            open={() => select({ relation: search.get('edge') ?? undefined })}
          />
        </>
      )}
    </>
  );
}

function DirectionLegend({ view }: { view: ModelView }) {
  const kinds = new Set(view.projection.edges.map((edge) => edge.kind));
  if (!kinds.has('interaction') && !kinds.has('data_flow')) return null;
  return (
    <div className="model-direction-legend" role="group" aria-label="Направление стрелок">
      {kinds.has('data_flow') && (
        <span className="model-flow-line">Данные идут от источника к получателю</span>
      )}
      {kinds.has('interaction') && <span>Вызов направлен от инициатора к получателю</span>}
    </div>
  );
}

function DiagramMeaning({ view }: { view: ModelView }) {
  const kinds = new Set(view.projection.edges.map((edge) => edge.kind));
  const calls = kinds.has('interaction');
  const flows = kinds.has('data_flow');
  return (
    <div>
      {calls && flows ? (
        <p>
          Смешанное представление. Стрелки вызовов направлены от инициатора к получателю; стрелки
          потоков — по движению данных. Направления могут различаться.
        </p>
      ) : calls ? (
        <p>Стрелки вызовов показывают направление вызова: инициатор → получатель.</p>
      ) : flows ? (
        <p>
          Стрелки потоков показывают направление передачи данных: источник → получатель. Вызов за
          данными может идти в обратную сторону.
        </p>
      ) : null}
      {kinds.has('association') && (
        <p>
          Ассоциации показывают связи между объектами и сами по себе не означают вызов или передачу
          данных. Типы связей указаны в матрице.
        </p>
      )}
      {kinds.size === 0 && <p>В этом представлении связи не показаны.</p>}
      {(calls || flows) && (
        <p>Вызов показывает, кто обращается к системе; поток — откуда и куда передаются данные.</p>
      )}
      <p>
        Обозначения ArchiMate · VIEW-01. Голубым показаны приложения и данные, зелёным — платформы,
        жёлтым — участники. Пунктир показывает поток или доступ к данным, сплошная стрелка — вызов.
      </p>
      <p>
        Режим «Для чтения» сохраняет масштаб от 100%. «По ширине» помещает в окно все столбцы. «Вся
        схема» показывает диаграмму целиком. Меняйте масштаб с помощью Ctrl/⌘ и колеса мыши или
        клавиш +/−. Нажмите 0 для возврата к 100%.
      </p>
    </div>
  );
}

function svgImage(svg: string) {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function ObjectDialog({ view, search, select, changeView, data }: ViewProps) {
  const id = search.get('object');
  if (!id) return null;
  const object = view.objects.find((item) => item.object.id === id);
  if (!object) return <p role="alert">Объект отсутствует в выбранном виде этой редакции.</p>;
  return (
    <ObjectDetails
      entry={object}
      data={data}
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
      showInteraction={(id) => openRelatedInteraction(select, id)}
    />
  );
}

function openRelatedInteraction(select: Selection, id: string) {
  select({
    section: 'interactions',
    tab: 'matrix',
    interaction: id,
    relation: undefined,
    data: undefined,
    edge: undefined,
  });
}

function InteractionDialog(props: ContentProps & { interactions: ModelInteractions }) {
  const { search, select } = props;
  const kind = (['interaction', 'interface', 'system'] as const).find((key) => search.has(key));
  if (!kind) return null;
  return (
    <InteractionDetails
      interactions={props.interactions}
      selected={{ kind, id: search.get(kind)! }}
      viewId={props.view.projection.view_id}
      close={() => select({ interaction: undefined, interface: undefined, system: undefined })}
      openInterface={(id) => select({ interface: id, interaction: undefined, system: undefined })}
      showInteraction={props.showInteraction}
      showFlow={props.showFlow}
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
    <DiagramDiagnostics className="model-provenance">
      <p>{view.revision_label}</p>
      {view.source.kind === 'git' && <p>Git SHA: {view.source.sha}</p>}
      <p>SHA-256 модели: {view.model_digest}</p>
      <p>SHA-256 SVG: {view.svg_digest}</p>
      <p>Вид: {view.projection.view_id}</p>
      <p>
        Профиль: {view.projection.profile}. Автоматическая компоновка; координаты модели не
        редактируются.
      </p>
    </DiagramDiagnostics>
  );
}
