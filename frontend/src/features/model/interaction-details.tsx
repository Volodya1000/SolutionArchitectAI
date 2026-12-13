import { useEffect, useRef, useState } from 'react';
import type { DataFlowRow } from '../../shared/api/resources/model-data';
import type {
  ModelInteractions,
  SystemRow,
  InterfaceRow,
  InteractionRow,
} from '../../shared/api/resources/model-interactions';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { OriginalText } from '../../shared/ui/content/readable-content';
import { revisionLabel } from '../../shared/ui/labels/revision-label';
import { attributeName, formatValue, kindName, modelName } from './model-format';
import { ModelEvidence, ModelPurpose } from './model-evidence';
import { DataDiscussButton, DataProposal } from './data-discussion';
import { interactionChangeContext } from './interaction-context';
import { isTechnicalBasis } from './data-context';
import {
  InteractionFlows,
  InterfaceSummary,
  type InteractionSelection,
} from './interaction-tables';

type DetailProps = {
  interactions: ModelInteractions;
  selected: { kind: InteractionSelection; id: string };
  viewId: string;
  close: () => void;
  openInterface: (id: string) => void;
  showInteraction: (row: InteractionRow) => void;
  showFlow: (row: DataFlowRow) => void;
};
type Row = SystemRow | InterfaceRow | InteractionRow;

export function InteractionDetails(props: DetailProps) {
  const { interactions, selected } = props;
  const collection =
    selected.kind === 'interaction'
      ? interactions.interactions
      : selected.kind === 'interface'
        ? interactions.interfaces
        : interactions.systems;
  const row = collection.find((item) => item.id === selected.id);
  if (!row) return <p role="alert">Объект отсутствует в выбранной редакции.</p>;
  return <InteractionDetailDialog key={`${selected.kind}:${row.id}`} {...props} row={row} />;
}

function InteractionDetailDialog({
  interactions,
  selected,
  row,
  viewId,
  close,
  openInterface,
  showInteraction,
  showFlow,
}: DetailProps & { row: Row }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [proposing, setProposing] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const context = 'kind' in row ? null : interactionChangeContext(interactions.source, viewId, row);
  return (
    <dialog
      ref={dialog}
      className="model-object-dialog data-detail-dialog"
      aria-labelledby="interaction-detail-title"
      onClose={close}
    >
      <InteractionHeading
        interactions={interactions}
        selected={selected}
        row={row}
        close={() => dialog.current?.close()}
      />
      <ModelPurpose row={row} />
      <InteractionProperties row={row} openInterface={openInterface} showFlow={showFlow} />
      {'kind' in row &&
        interactions.interactions
          .filter((call) => call.initiator.id === row.id || call.receiver.id === row.id)
          .map((call) => (
            <section key={call.id}>
              <h3>{modelName(call.name)}</h3>
              <p>
                {modelName(call.initiator.name)} → {modelName(call.receiver.name)}
              </p>
              <InteractionFlows row={call} showFlow={showFlow} />
            </section>
          ))}
      <ModelEvidence data={interactions} row={row} />
      <div className="data-detail-actions">
        {'initiator' in row && (
          <Button
            variant="outline"
            disabled={row.usages.length === 0}
            onClick={() => showInteraction(row)}
          >
            Показать на схеме
          </Button>
        )}
        {context && (
          <>
            <DataDiscussButton context={context} />
            <Button onClick={() => setProposing(!proposing)} aria-expanded={proposing}>
              Предложить изменение
            </Button>
          </>
        )}
      </div>
      {proposing && context && <DataProposal context={context} />}
      <InteractionTechnicalDetails interactions={interactions} row={row} />
    </dialog>
  );
}

function InteractionHeading({
  interactions,
  selected,
  row,
  close,
}: Pick<DetailProps, 'interactions' | 'selected' | 'close'> & { row: Row }) {
  const title =
    selected.kind === 'interaction'
      ? 'Взаимодействие'
      : selected.kind === 'interface'
        ? 'Интерфейс'
        : kindName('kind' in row ? row.kind : 'system');
  const revision =
    interactions.source.kind === 'draft'
      ? `Черновик №${interactions.source.version}`
      : revisionLabel(interactions.revision_label, interactions.source.sha);
  return (
    <div className="model-object-heading">
      <div>
        <p className="eyebrow">
          {title} · {revision}
        </p>
        <h2 id="interaction-detail-title">{modelName(row.name)}</h2>
      </div>
      <Button variant="outline" onClick={close}>
        Закрыть свойства
      </Button>
    </div>
  );
}

function InteractionProperties({
  row,
  openInterface,
  showFlow,
}: Pick<DetailProps, 'openInterface' | 'showFlow'> & { row: Row }) {
  if (!('initiator' in row))
    return (
      <>
        <dl className="data-properties">
          <dt>Владелец</dt>
          <dd>{displayText(row.owner?.name ?? 'Не задан')}</dd>
        </dl>
        {'protocol' in row && <InterfaceSummary row={row} />}
      </>
    );
  return (
    <>
      <dl className="data-properties">
        <dt>Инициатор вызова</dt>
        <dd>{displayText(row.initiator.name)}</dd>
        <dt>Получатель вызова</dt>
        <dd>{displayText(row.receiver.name)}</dd>
        <dt>Интерфейс</dt>
        <dd>
          {row.interface ? (
            <Button variant="ghost" onClick={() => openInterface(row.interface!.id)}>
              {modelName(row.interface.name)}
            </Button>
          ) : (
            'Не задан'
          )}
        </dd>
      </dl>
      <InterfaceSummary row={row} />
      <h3>Связанные потоки данных</h3>
      <InteractionFlows row={row} showFlow={showFlow} />
    </>
  );
}

function InteractionTechnicalDetails({
  interactions,
  row,
}: {
  interactions: ModelInteractions;
  row: Row;
}) {
  return (
    <>
      <details>
        <summary>Все свойства</summary>
        <dl className="data-properties">
          {row.attributes
            .filter((item) => item.name !== 'role' && item.name !== 'purpose')
            .map((item) => (
              <div key={item.name}>
                <dt>{attributeName(item.name)}</dt>
                <dd>{formatValue(item.value)}</dd>
              </div>
            ))}
        </dl>
      </details>
      <details className="model-provenance">
        <summary>Технические сведения</summary>
        <p>Предметный ID: {row.id}</p>
        <p>Редакция объекта: {row.revision}</p>
        <p>SHA-256 модели: {interactions.model_digest}</p>
        {row.provenance.basis?.filter(isTechnicalBasis).map((basis) => (
          <p key={basis}>{basis}</p>
        ))}
        <OriginalText text={JSON.stringify(row, null, 2)} label="Исходные свойства" />
      </details>
    </>
  );
}
