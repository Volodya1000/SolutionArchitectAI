import { attributeName, kindName, formatValue } from './model-format';
import { displayText } from '../../shared/ui/content/display-text';
import type { ModelView } from '../../shared/api/resources/diagrams';
import { Button } from '../../shared/ui/button';

type ModelTableProps = { view: ModelView; openObject: (id: string) => void };

export function ModelCatalog({
  view,
  openObject,
  compact = false,
}: ModelTableProps & { compact?: boolean }) {
  const Heading = compact ? 'h2' : 'h3';
  return (
    <section className="model-catalog" aria-label="Объекты выбранного вида">
      <Heading>Объекты вида ({view.objects.length})</Heading>
      {view.objects.length === 0 && <p>В этом виде пока нет объектов.</p>}
      <ul>
        {view.objects.map(({ object, usages }) => (
          <li key={object.id}>
            <Button variant="ghost" onClick={() => openObject(object.id)}>
              {displayText(object.name)}
            </Button>
            <span>
              {kindName(object.kind)} · Использований: {usages.length}
            </span>
            {!compact && (
              <p>
                {object.attributes
                  .filter((attribute) => attribute.name !== 'role')
                  .map(
                    (attribute) =>
                      `${attributeName(attribute.name)}: ${formatValue(attribute.value)}`,
                  )
                  .join(' · ') || 'Дополнительные свойства не заданы'}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ModelRelations({ view, openObject }: ModelTableProps) {
  const name = (id: string) =>
    view.objects.find((entry) => entry.object.id === id)?.object.name ?? id;
  return (
    <section aria-label="Матрица связей">
      {view.projection.edges.length === 0 ? (
        <p>В этом виде пока нет отношений.</p>
      ) : (
        <div className="model-table-scroll">
          <table>
            <thead>
              <tr>
                <th>Отношение</th>
                <th>Тип</th>
                <th>Откуда</th>
                <th>Куда</th>
              </tr>
            </thead>
            <tbody>
              {view.projection.edges.map((edge) => (
                <tr key={edge.instance_id}>
                  <td>
                    {displayText(edge.name)}
                    <details>
                      <summary>Идентификаторы</summary>
                      <p>Отношение: {edge.entity_id}</p>
                      <p>Вхождение: {edge.instance_id}</p>
                      <p>
                        Узлы: {edge.source_node_id} → {edge.target_node_id}
                      </p>
                    </details>
                  </td>
                  <td>
                    {edge.kind === 'data_flow'
                      ? 'Передача данных'
                      : edge.kind === 'interaction'
                        ? 'Инициатор → получатель'
                        : 'Связь объектов'}
                  </td>
                  <td>
                    <Button variant="ghost" onClick={() => openObject(edge.source_id)}>
                      {name(edge.source_id)}
                    </Button>
                  </td>
                  <td>
                    <Button variant="ghost" onClick={() => openObject(edge.target_id)}>
                      {name(edge.target_id)}
                    </Button>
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
