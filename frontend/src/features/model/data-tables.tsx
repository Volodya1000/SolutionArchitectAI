import { ArrowRight, ArrowUpRight } from 'lucide-react';
import type { DataFlowRow, DataSetRow, ModelData } from '../../shared/api/resources/model-data';
import { accessName, modelName } from './model-format';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';

type DataTableProps = {
  data: ModelData;
  open: (kind: 'data' | 'flow', id: string) => void;
  showFlow: (flow: DataFlowRow) => void;
  showInteraction?: ((id: string) => void) | undefined;
};

export function DataCatalog({ data, open, showFlow }: DataTableProps) {
  return (
    <section aria-label="Каталог наборов данных">
      <div className="data-table-heading">
        <span className="data-artifact">A-02</span>
        <p>Наборы данных · {data.data_sets.length}</p>
      </div>
      {data.data_sets.length === 0 ? (
        <p>В этой редакции наборы данных ещё не описаны.</p>
      ) : (
        <div className="model-table-scroll data-table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Набор данных</th>
                <th>Свойства</th>
                <th>Связанные потоки</th>
              </tr>
            </thead>
            <tbody>
              {data.data_sets.map((row) => (
                <tr key={row.id}>
                  <td>
                    <Button variant="ghost" onClick={() => open('data', row.id)}>
                      {modelName(row.name)}
                    </Button>
                  </td>
                  <td>
                    <DataSetSummary row={row} />
                  </td>
                  <td>
                    <DataSetFlows data={data} id={row.id} showFlow={showFlow} />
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

function DataSetSummary({ row }: { row: DataSetRow }) {
  return (
    <dl className="data-summary">
      {row.composition && (
        <>
          <dt>Состав</dt>
          <dd>{displayText(row.composition)}</dd>
        </>
      )}
      <dt>Классификация</dt>
      <dd>{displayText(row.classification ?? 'Не задана')}</dd>
      <dt>Хранилище</dt>
      <dd>{displayText(row.storage?.name ?? row.storage_description ?? 'Не задано')}</dd>
      <dt>Срок хранения</dt>
      <dd>{displayText(row.retention_period ?? 'Не задан')}</dd>
      {row.periodicity && (
        <>
          <dt>Обновление</dt>
          <dd>{displayText(row.periodicity)}</dd>
        </>
      )}
    </dl>
  );
}

function DataSetFlows({
  data,
  id,
  showFlow,
}: Pick<DataTableProps, 'data' | 'showFlow'> & { id: string }) {
  const flows = data.flows.filter((flow) => flow.data_sets.some((item) => item.id === id));
  if (flows.length === 0) return <span className="data-muted">Потоки не заданы</span>;
  return (
    <div className="data-row-actions">
      {flows.map((flow) => (
        <Button
          key={flow.id}
          variant="ghost"
          disabled={flow.usages.length === 0}
          onClick={() => showFlow(flow)}
        >
          {modelName(flow.name)} <ArrowUpRight size={15} aria-hidden="true" />
        </Button>
      ))}
    </div>
  );
}

export function FlowMatrix({ data, open, showFlow, showInteraction }: DataTableProps) {
  return (
    <section aria-label="Матрица потоков данных">
      <div className="data-table-heading">
        <span className="data-artifact">A-02</span>
        <p>Направления передачи данных · {data.flows.length}</p>
      </div>
      {data.flows.length === 0 ? (
        <p>В этой редакции потоки данных ещё не описаны.</p>
      ) : (
        <div className="model-table-scroll data-table-scroll">
          <table className="data-table flow-table">
            <thead>
              <tr>
                <th>Источник → получатель</th>
                <th>Данные и доступ</th>
                <th>Когда</th>
                <th>
                  <span className="sr-only">Действия</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.flows.map((flow) => (
                <tr key={flow.id}>
                  <td data-label="Источник → получатель">
                    <div className="data-direction">
                      <span>{displayText(flow.source.name)}</span>
                      <ArrowRight size={16} aria-hidden="true" />
                      <span>{displayText(flow.target.name)}</span>
                    </div>
                    <Button
                      variant="ghost"
                      className="data-flow-name"
                      onClick={() => open('flow', flow.id)}
                    >
                      {modelName(flow.name)}
                    </Button>
                  </td>
                  <td data-label="Данные и доступ">
                    <div className="data-row-actions">
                      {flow.data_sets.map((item) => (
                        <Button key={item.id} variant="ghost" onClick={() => open('data', item.id)}>
                          {displayText(item.name)}
                        </Button>
                      ))}
                    </div>
                    <span className="data-access">{accessName(flow.access_mode)}</span>
                    {flow.interaction_id && showInteraction && (
                      <Button
                        variant="ghost"
                        onClick={() => showInteraction(flow.interaction_id!)}
                        aria-label={`Вызов для потока: ${modelName(flow.name)}`}
                      >
                        {flow.interface
                          ? `Интерфейс: ${modelName(flow.interface.name)}`
                          : 'Связанный вызов'}
                      </Button>
                    )}
                  </td>
                  <td data-label="Когда">
                    <p>{displayText(flow.periodicity ?? 'Периодичность не задана')}</p>
                    {flow.transfer_window && (
                      <p className="data-muted">{displayText(flow.transfer_window)}</p>
                    )}
                    {flow.readiness && <p className="data-muted">{displayText(flow.readiness)}</p>}
                  </td>
                  <td>
                    <Button
                      variant="outline"
                      disabled={flow.usages.length === 0}
                      onClick={() => showFlow(flow)}
                      aria-label={`На схеме: ${modelName(flow.name)}`}
                    >
                      На схеме <ArrowUpRight size={15} aria-hidden="true" />
                    </Button>
                    {flow.usages.length === 0 && (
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
