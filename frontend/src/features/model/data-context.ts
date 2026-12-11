import type { DiagramSource } from '../../shared/api/resources/diagrams';
import type { DataSetRow, DataFlowRow } from '../../shared/api/resources/model-data';
import type { DataChangeContext } from './data-discussion';
import { modelName } from './model-format';

export function dataChangeContext(
  source: DiagramSource,
  viewId: string,
  row: DataSetRow | DataFlowRow,
): DataChangeContext {
  const revision =
    source.kind === 'draft' ? `черновик №${source.version}` : 'выбранная опубликованная редакция';
  const direction =
    'source' in row ? ` Направление данных: ${row.source.name} → ${row.target.name}.` : '';
  return {
    subjectId: row.id,
    source,
    targetId: row.id,
    name: modelName(row.name),
    viewId,
    ...(source.kind === 'draft' ? { version: source.version } : {}),
    request: `Обсудим изменение ${'source' in row ? 'потока' : 'набора данных'} «${modelName(row.name)}» (${revision}).${direction} Предложи изменение с основанием, альтернативой и сравнением свойств. Сохрани остальные принятые свойства.`,
  };
}

export function isTechnicalBasis(value: string): boolean {
  return (
    /^context:[a-f0-9]{64}$/iu.test(value) ||
    /^analysis:[a-z_]+:[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}:[1-9]\d*$/iu.test(
      value,
    )
  );
}
