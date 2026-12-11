import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowRight } from 'lucide-react';
import type { DataSetRow, DataFlowRow, ModelData } from '../../shared/api/resources/model-data';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { OriginalText, ReadableContent } from '../../shared/ui/content/readable-content';
import { accessName, attributeName, formatValue, modelName } from './model-format';
import { DataDiscussButton, DataProposal } from './data-discussion';
import { dataChangeContext, isTechnicalBasis } from './data-context';

export function DataDetails({
  data,
  selected,
  viewId,
  close,
  showFlow,
}: {
  data: ModelData;
  selected: { kind: 'data' | 'flow'; id: string };
  viewId: string;
  close: () => void;
  showFlow: (flow: DataFlowRow) => void;
}) {
  const row =
    selected.kind === 'data'
      ? data.data_sets.find((item) => item.id === selected.id)
      : data.flows.find((item) => item.id === selected.id);
  if (!row) return <p role="alert">Объект отсутствует в выбранной редакции.</p>;
  return (
    <DataDetailDialog
      key={`${selected.kind}:${row.id}`}
      data={data}
      row={row}
      viewId={viewId}
      close={close}
      showFlow={showFlow}
    />
  );
}

function DataDetailDialog({
  data,
  row,
  viewId,
  close,
  showFlow,
}: {
  data: ModelData;
  row: DataSetRow | DataFlowRow;
  viewId: string;
  close: () => void;
  showFlow: (flow: DataFlowRow) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [proposing, setProposing] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const context = dataChangeContext(data.source, viewId, row);
  return (
    <dialog
      ref={dialog}
      className="model-object-dialog data-detail-dialog"
      aria-labelledby="data-detail-title"
      onClose={close}
    >
      <div className="model-object-heading">
        <div>
          <p className="eyebrow">
            {'source' in row ? 'Поток данных' : 'Набор данных'} · {readableRevision(data)}
          </p>
          <h2 id="data-detail-title">{modelName(row.name)}</h2>
        </div>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть свойства
        </Button>
      </div>
      {'source' in row ? <FlowProperties row={row} /> : <DataSetProperties row={row} />}
      <ExtraProperties row={row} />
      <DataProvenance data={data} row={row} />
      <div className="data-detail-actions">
        {'source' in row && (
          <Button
            variant="outline"
            disabled={row.usages.length === 0}
            onClick={() => showFlow(row)}
          >
            Показать на схеме
          </Button>
        )}
        <DataDiscussButton context={context} />
        <Button onClick={() => setProposing(!proposing)} aria-expanded={proposing}>
          Предложить изменение
        </Button>
      </div>
      {proposing && <DataProposal context={context} />}
      <details className="model-provenance">
        <summary>Технические сведения</summary>
        <p>Предметный ID: {row.id}</p>
        <p>Редакция объекта: {row.revision}</p>
        <p>SHA-256 модели: {data.model_digest}</p>
        {row.provenance.basis?.filter(isTechnicalBasis).map((basis) => (
          <p key={basis}>{basis}</p>
        ))}
        <OriginalText text={JSON.stringify(row, null, 2)} label="Исходные свойства" />
      </details>
    </dialog>
  );
}

function Property({ name, children }: { name: string; children: ReactNode }) {
  return (
    <>
      <dt>{name}</dt>
      <dd>{children ?? 'Не задано'}</dd>
    </>
  );
}

function DataSetProperties({ row }: { row: DataSetRow }) {
  return (
    <dl className="data-properties">
      <Property name="Владелец">{row.owner?.name}</Property>
      <Property name="Хранилище">{row.storage?.name ?? row.storage_description}</Property>
      <Property name="Состав данных">{row.composition}</Property>
      <Property name="Платформа">{row.platform?.name}</Property>
      <Property name="Классификация">{row.classification}</Property>
      <Property name="Срок хранения">{row.retention_period}</Property>
      <Property name="Периодичность">{row.periodicity}</Property>
      <Property name="Готовность данных">{row.readiness}</Property>
    </dl>
  );
}

function FlowProperties({ row }: { row: DataFlowRow }) {
  return (
    <dl className="data-properties">
      <Property name="Направление">
        <span className="data-direction">
          {displayText(row.source.name)}
          <ArrowRight size={16} aria-label="передаёт данные в" />
          {displayText(row.target.name)}
        </span>
      </Property>
      <Property name="Данные">
        {row.data_sets.map((item) => displayText(item.name)).join(', ') || 'Не заданы'}
      </Property>
      <Property name="Доступ">{accessName(row.access_mode)}</Property>
      <Property name="Периодичность">{row.periodicity}</Property>
      <Property name="Окно передачи">{row.transfer_window}</Property>
      <Property name="Готовность источника">{row.readiness}</Property>
    </dl>
  );
}

function ExtraProperties({ row }: { row: DataSetRow | DataFlowRow }) {
  if (row.attributes.length === 0) return null;
  return (
    <details>
      <summary>Все свойства</summary>
      <dl className="data-properties">
        {row.attributes
          .filter((item) => item.name !== 'role')
          .map((item) => (
            <div key={item.name}>
              <Property name={attributeName(item.name)}>{formatValue(item.value)}</Property>
            </div>
          ))}
      </dl>
    </details>
  );
}

function DataProvenance({ data, row }: { data: ModelData; row: DataSetRow | DataFlowRow }) {
  const scope = useTaskScope();
  const sources = data.sources.filter((source) => row.provenance.source_ids.includes(source.id));
  return (
    <section className="data-evidence" aria-label="Основание данных">
      <h3>Основание</h3>
      {row.provenance.fragment && <ReadableContent text={row.provenance.fragment} />}
      {row.provenance.basis
        ?.filter((basis) => !isTechnicalBasis(basis))
        .map((basis, index) => (
          <ReadableContent key={index} text={basis} />
        ))}
      {sources.map((source) => (
        <div key={source.id}>
          {source.quote && (
            <blockquote>
              <ReadableContent text={source.quote} />
            </blockquote>
          )}
          {source.view_url && (
            <a href={scope.href(source.view_url)} target="_blank" rel="noreferrer">
              Открыть источник · {displayText(source.locator)}
            </a>
          )}
        </div>
      ))}
      {sources.length === 0 && (
        <p className="data-muted">
          Источник прямо не связан с этим объектом. Основание изменения нужно проверить в
          предложении.
        </p>
      )}
    </section>
  );
}

function readableRevision(data: ModelData): string {
  return data.source.kind === 'draft'
    ? `Черновик №${data.source.version}`
    : data.revision_label
        .split(' · ')
        .filter(
          (part) => !part.includes(data.source.kind === 'git' ? data.source.sha.slice(0, 8) : ''),
        )
        .join(' · ');
}
