import { z } from 'zod';
import type { EntityDiff, ModelDiff } from '../../shared/api/generated/types.gen';
import { displayText } from '../../shared/ui/content/display-text';

const recordSchema = z.record(z.string(), z.unknown());
const attributesSchema = z.array(z.object({ name: z.string(), value: z.unknown() }));
const collections: Readonly<Record<string, string>> = {
  objects: 'Объект',
  relationships: 'Связь',
  requirements: 'Требование',
  rules: 'Правило',
  sources: 'Источник',
  decisions: 'Решение',
  checks: 'Проверка',
  views: 'Вид',
};
const fields: Readonly<Record<string, string>> = {
  name: 'Название',
  normalized_text: 'Формулировка',
  attributes: 'Свойства',
  source_id: 'Откуда',
  target_id: 'Куда',
  type: 'Тип',
  kind: 'Тип',
  responsibility: 'Ответственность',
  schedule: 'Расписание',
  owner_id: 'Владелец',
  storage_id: 'Хранилище',
  platform_id: 'Платформа',
  interface_id: 'Интерфейс',
  interaction_id: 'Связанное взаимодействие',
  semantics: 'Состав данных и параметры связи',
  data_ids: 'Состав данных',
  access_mode: 'Доступ',
  evidence: 'Основания',
  status: 'Статус',
  nodes: 'Вхождения',
  edges: 'Связи вида',
  revision: 'Редакция',
};
const changes = { added: 'Добавлено', changed: 'Изменено', deleted: 'Удалено' };
const referenceFields = new Set([
  'source_id',
  'target_id',
  'owner_id',
  'storage_id',
  'platform_id',
  'interface_id',
  'interaction_id',
  'data_ids',
  'semantics',
  'nodes',
  'edges',
  'references',
]);
const technicalFields = new Set([
  'id',
  'revision',
  'quality',
  'provenance',
  'approval',
  'sha256',
  'digest',
  'model_digest',
  'file_id',
  'version_id',
  'fragment_id',
  'tree_sha',
  'commit_sha',
  'source_versions',
  'source_ids',
  'requirement_refs',
  'rule_refs',
  'decision_refs',
  'subject_refs',
  ...referenceFields,
]);

function record(content: string | null | undefined): Record<string, unknown> {
  if (!content) return {};
  try {
    return recordSchema.parse(JSON.parse(content));
  } catch {
    return {};
  }
}
function display(value: unknown): string {
  if (value === undefined || value === null) return 'Отсутствует';
  if (Array.isArray(value) && value.length > 0) {
    const attributes = attributesSchema.safeParse(value);
    if (attributes.success)
      return attributes.data
        .map(
          (attribute) => `${fields[attribute.name] ?? attribute.name}: ${display(attribute.value)}`,
        )
        .join('\n');
  }
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}
function changedFields(entity: EntityDiff) {
  if (entity.change !== 'changed') return changes[entity.change];
  const visible = entity.fields.filter(
    (field) => !technicalFields.has(field) || referenceFields.has(field),
  );
  return [changes[entity.change], ...visible.map((field) => fields[field] ?? field)].join(' · ');
}
function entityRecords(diff: ModelDiff, entity: EntityDiff) {
  const file = diff.files.find((entry) => entry.path === `${entity.collection}/${entity.id}.json`);
  return { before: record(file?.before), after: record(file?.after) };
}

export function RepositoryDiffSummary({ diff }: { diff: ModelDiff }) {
  const entities = diff.entities.filter((entity) => entity.collection !== 'checks');
  const checkCount = diff.entities.length - entities.length;
  return (
    <div className="repository-diff-summary">
      {entities.length === 0 && checkCount === 0 ? (
        <p>Предметные объекты не изменены. В полном diff доступны изменения файлов.</p>
      ) : (
        <ul>
          {entities.slice(0, 3).map((entity) => {
            const { before, after } = entityRecords(diff, entity);
            const title = after['name'] ?? after['code'] ?? before['name'] ?? before['code'];
            return (
              <li key={`${entity.collection}/${entity.id}`}>
                <strong>
                  {collections[entity.collection] ?? entity.collection}
                  {title ? `: ${displayText(display(title))}` : ''}
                </strong>
                <span>{changedFields(entity)}</span>
              </li>
            );
          })}
        </ul>
      )}
      {entities.length > 3 && <p>Ещё {entities.length - 3} изменений — в полном сравнении.</p>}
      {checkCount > 0 && <p>Обновлены результаты проверок ({checkCount}).</p>}
    </div>
  );
}

export function RepositoryModelDiff({ diff, label }: { diff: ModelDiff; label: string }) {
  const checks = diff.entities.filter((entity) => entity.collection === 'checks');
  return (
    <section className="repository-diff" aria-label={label}>
      <h3>{label}</h3>
      {diff.files.length === 0 && <p>Предметных изменений относительно этой базы нет.</p>}
      {diff.entities
        .filter((entity) => entity.collection !== 'checks')
        .map((entity) => (
          <EntityChange key={`${entity.collection}/${entity.id}`} entity={entity} diff={diff} />
        ))}
      {checks.length > 0 && (
        <details>
          <summary>Изменения проверок ({checks.length})</summary>
          {checks.map((entity) => (
            <EntityChange key={entity.id} entity={entity} diff={diff} />
          ))}
        </details>
      )}
      {diff.files.length > 0 && (
        <details>
          <summary>Полный diff файлов ({diff.files.length})</summary>
          {diff.files.map((file) => (
            <details key={file.path}>
              <summary>
                {changes[file.change]} · {file.path}
              </summary>
              <div className="repository-diff-values">
                <div>
                  <h4>В HEAD</h4>
                  <pre>{file.before ?? 'Отсутствует'}</pre>
                </div>
                <div>
                  <h4>В выбранном черновике</h4>
                  <pre>{file.after ?? 'Отсутствует'}</pre>
                </div>
              </div>
            </details>
          ))}
        </details>
      )}
    </section>
  );
}
function EntityChange({ entity, diff }: { entity: EntityDiff; diff: ModelDiff }) {
  const { before, after } = entityRecords(diff, entity);
  const technical = entity.fields.filter((field) => technicalFields.has(field));
  const title = after['name'] ?? after['code'] ?? before['name'] ?? before['code'];
  return (
    <article className="repository-entity-change">
      <h4>
        {collections[entity.collection] ?? entity.collection}
        {title ? ` · ${displayText(display(title))}` : ''}
      </h4>
      <p className="repository-change-label">{changedFields(entity)}</p>
      <ReferenceNames entity={entity} diff={diff} before={before} after={after} />
      <ChangedValues
        names={entity.fields.filter((field) => !technicalFields.has(field))}
        before={before}
        after={after}
      />
      {entity.fields.includes('semantics') && (
        <ChangedValues
          names={['access_mode']}
          before={semanticProperties(before['semantics'])}
          after={semanticProperties(after['semantics'])}
        />
      )}
      <details>
        <summary>Технические поля объекта</summary>
        <p>
          Предметный ID: <code>{entity.id}</code>
        </p>
        <ChangedValues names={technical} before={before} after={after} />
      </details>
    </article>
  );
}
function ChangedValues({
  names,
  before,
  after,
}: {
  names: string[];
  before: Record<string, unknown>;
  after: Record<string, unknown>;
}) {
  return names.map((field) => (
    <div key={field} className="repository-diff-field">
      <h5>{fields[field] ?? field}</h5>
      <div className="repository-diff-values">
        <div>
          <span>В HEAD</span>
          <pre>{displayField(field, before[field])}</pre>
        </div>
        <div>
          <span>В черновике</span>
          <pre>{displayField(field, after[field])}</pre>
        </div>
      </div>
    </div>
  ));
}

function semanticProperties(value: unknown): Record<string, unknown> {
  const parsed = recordSchema.safeParse(value);
  return parsed.success ? parsed.data : {};
}

function displayField(field: string, value: unknown): string {
  if (field !== 'access_mode' || typeof value !== 'string') return display(value);
  const labels: Readonly<Record<string, string>> = {
    read: 'Чтение',
    write: 'Запись',
    read_write: 'Чтение и запись',
    not_applicable: 'Не применимо',
  };
  return labels[value] ?? display(value);
}

function ReferenceNames({
  entity,
  diff,
  before,
  after,
}: {
  entity: EntityDiff;
  diff: ModelDiff;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
}) {
  return entity.fields
    .filter((field) => referenceFields.has(field))
    .map((field) => {
      const oldName = referenceName(diff, before[field], 'before');
      const newName = referenceName(diff, after[field], 'after');
      return oldName || newName ? (
        <p key={field}>
          {fields[field] ?? field}: {oldName ?? 'Связанный объект'} →{' '}
          {newName ?? 'Связанный объект'}
        </p>
      ) : null;
    });
}

function referenceName(diff: ModelDiff, id: unknown, snapshot: 'before' | 'after'): string | null {
  if (typeof id !== 'string') return null;
  for (const file of diff.files) {
    const entry = record(file[snapshot]);
    if (entry['id'] === id && typeof entry['name'] === 'string') return displayText(entry['name']);
  }
  return null;
}
