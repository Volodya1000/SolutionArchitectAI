import { ArrowRight, ArrowUpRight } from 'lucide-react';
import type {
  ModelInteractions,
  InteractionRow,
  InterfaceRow,
} from '../../shared/api/resources/model-interactions';
import type { DataFlowRow } from '../../shared/api/resources/model-data';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { kindName, modelName } from './model-format';

export type InteractionSelection = 'system' | 'interface' | 'interaction';
export type InteractionTableProps = {
  interactions: ModelInteractions;
  open: (kind: InteractionSelection, id: string) => void;
  showInteraction: (row: InteractionRow) => void;
  showFlow: (row: DataFlowRow) => void;
};

export function InteractionCatalog({ interactions, open }: InteractionTableProps) {
  return (
    <section aria-label="Каталог систем и интерфейсов">
      <div className="data-table-heading">
        <span className="data-artifact">A-04</span>
        <p>
          Системы и компоненты · {interactions.systems.length}. Интерфейсы ·{' '}
          {interactions.interfaces.length}
        </p>
      </div>
      <h3>Системы и компоненты</h3>
      {interactions.systems.length === 0 ? (
        <p>В этой редакции системы ещё не описаны.</p>
      ) : (
        <div className="model-table-scroll data-table-scroll">
          <table className="data-table flow-table">
            <thead>
              <tr>
                <th>Система или компонент</th>
                <th>Тип</th>
                <th>Владелец</th>
              </tr>
            </thead>
            <tbody>
              {interactions.systems.map((row) => (
                <tr key={row.id}>
                  <td data-label="Система или компонент">
                    <Button variant="ghost" onClick={() => open('system', row.id)}>
                      {modelName(row.name)}
                    </Button>
                  </td>
                  <td data-label="Тип">{kindName(row.kind)}</td>
                  <td data-label="Владелец">{displayText(row.owner?.name ?? 'Не задан')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h3>Интерфейсы</h3>
      {interactions.interfaces.length === 0 ? (
        <p>В этой редакции интерфейсы ещё не описаны.</p>
      ) : (
        <div className="model-table-scroll data-table-scroll">
          <table className="data-table flow-table">
            <thead>
              <tr>
                <th>Интерфейс</th>
                <th>Владелец</th>
                <th>Протокол и защита</th>
              </tr>
            </thead>
            <tbody>
              {interactions.interfaces.map((row) => (
                <tr key={row.id}>
                  <td data-label="Интерфейс">
                    <Button variant="ghost" onClick={() => open('interface', row.id)}>
                      {modelName(row.name)}
                    </Button>
                  </td>
                  <td data-label="Владелец">{displayText(row.owner?.name ?? 'Не задан')}</td>
                  <td data-label="Протокол и защита">
                    <InterfaceSummary row={row} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function InteractionMatrix({
  interactions,
  open,
  showInteraction,
  showFlow,
}: InteractionTableProps) {
  return (
    <section aria-label="Матрица вызовов">
      <div className="data-table-heading">
        <span className="data-artifact">A-04</span>
        <p>Технические вызовы · {interactions.interactions.length}</p>
      </div>
      <p className="interaction-direction-note">
        Направление вызова задаётся инициатором. Связанные данные могут передаваться в обратную
        сторону.
      </p>
      {interactions.interactions.length === 0 ? (
        <p>
          В этой редакции взаимодействия ещё не описаны. Подготовьте предложение по принятому
          основанию.
        </p>
      ) : (
        <div className="model-table-scroll data-table-scroll">
          <table className="data-table flow-table interaction-table">
            <thead>
              <tr>
                <th>Инициатор → получатель</th>
                <th>Интерфейс и защита</th>
                <th>Связанные потоки данных</th>
                <th>
                  <span className="sr-only">Действия</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {interactions.interactions.map((row) => (
                <tr key={row.id}>
                  <td data-label="Инициатор → получатель">
                    <div className="data-direction">
                      <span>{displayText(row.initiator.name)}</span>
                      <ArrowRight size={16} aria-hidden="true" />
                      <span>{displayText(row.receiver.name)}</span>
                    </div>
                    <Button
                      variant="ghost"
                      className="data-flow-name"
                      onClick={() => open('interaction', row.id)}
                    >
                      {modelName(row.name)}
                    </Button>
                  </td>
                  <td data-label="Интерфейс и защита">
                    {row.interface ? (
                      <Button variant="ghost" onClick={() => open('interface', row.interface!.id)}>
                        {modelName(row.interface.name)}
                      </Button>
                    ) : (
                      <p className="data-muted">Интерфейс не задан</p>
                    )}
                    <InterfaceSummary row={row} />
                  </td>
                  <td data-label="Связанные потоки данных">
                    <InteractionFlows row={row} showFlow={showFlow} />
                  </td>
                  <td>
                    <Button
                      variant="outline"
                      disabled={row.usages.length === 0}
                      onClick={() => showInteraction(row)}
                      aria-label={`На схеме: ${modelName(row.name)}`}
                    >
                      На схеме <ArrowUpRight size={15} aria-hidden="true" />
                    </Button>
                    {row.usages.length === 0 && (
                      <small className="data-muted">Не включён в вид</small>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function InterfaceSummary({
  row,
}: {
  row: Pick<InterfaceRow, 'protocol' | 'port' | 'security'> & { mode?: string | null };
}) {
  return (
    <dl className="data-summary interaction-summary">
      <dt>Протокол</dt>
      <dd>{displayText(row.protocol ?? 'Не задан')}</dd>
      <dt>Порт</dt>
      <dd>{displayText(row.port ?? 'Не задан')}</dd>
      <dt>Защита</dt>
      <dd>{displayText(row.security ?? 'Не задана')}</dd>
      {'mode' in row && (
        <>
          <dt>Режим</dt>
          <dd>{displayText(row.mode ?? 'Не задан')}</dd>
        </>
      )}
    </dl>
  );
}

export function InteractionFlows({
  row,
  showFlow,
}: {
  row: InteractionRow;
  showFlow: (row: DataFlowRow) => void;
}) {
  return row.flows.length === 0 ? (
    <p className="data-muted">Связанные потоки не заданы</p>
  ) : (
    <div className="data-row-actions">
      {row.flows.map((flow) => (
        <div key={flow.id}>
          <Button
            variant="ghost"
            onClick={() => showFlow(flow)}
            disabled={flow.usages.length === 0}
          >
            {modelName(flow.name)} <ArrowUpRight size={15} aria-hidden="true" />
          </Button>
          <p className="data-muted">
            {displayText(flow.source.name)} → {displayText(flow.target.name)}
          </p>
          {flow.data_sets.length > 0 && (
            <p>{flow.data_sets.map((set) => modelName(set.name)).join(', ')}</p>
          )}
          {flow.usages.length === 0 && <small className="data-muted">Поток не включён в вид</small>}
        </div>
      ))}
    </div>
  );
}
