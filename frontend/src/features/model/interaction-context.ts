import type { DiagramSource } from '../../shared/api/resources/diagrams';
import type { InteractionRow, InterfaceRow } from '../../shared/api/resources/model-interactions';
import type { DataChangeContext } from './data-discussion';
import { modelName } from './model-format';

export function interactionChangeContext(
  source: DiagramSource,
  viewId: string,
  row: InteractionRow | InterfaceRow,
): DataChangeContext {
  const direction =
    'initiator' in row ? ` Инициатор вызова: ${row.initiator.name} → ${row.receiver.name}.` : '';
  return {
    subjectId: row.id,
    targetId: row.id,
    source,
    viewId,
    designScope: 'interactions',
    name: modelName(row.name),
    ...(source.kind === 'draft' ? { version: source.version } : {}),
    request: `Предложи изменение ${'initiator' in row ? 'взаимодействия' : 'интерфейса'} «${modelName(row.name)}».${direction} Покажи основание, альтернативу и сравнение. Сохрани идентичность взаимодействия, направления связанных потоков и свойства остальных вызовов.`,
  };
}
