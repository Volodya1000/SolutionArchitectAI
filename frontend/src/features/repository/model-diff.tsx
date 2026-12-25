import { useState } from 'react';
import { categories } from '../../shared/api/resources/extractions';
import { z } from 'zod';
import type { EntityDiff, ModelDiff } from '../../shared/api/generated/types.gen';
import { displayText, displayTitle } from '../../shared/ui/content/display-text';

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
  category: 'Категория',
  original_name: 'Имя файла',
  evidence_status: 'Проверка цитаты',
  section: 'Раздел',
  result: 'Результат',
  subject: 'Что проверяется',
  freshness: 'Актуальность',
  original_text: 'Исходный текст',
  coverage: 'Полнота анализа',
  proposal: 'Предложение',
  code: 'Обозначение',
  quote: 'Цитата',
  title: 'Заголовок',
  text: 'Текст',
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
  'media_type',
  'size_bytes',
  'path',
  'evaluated_scope',
  'input_digest',
  'validator_id',
  'validator_version',
  'layout_dependent',
  'coverage',
  'evidence',
  'locator',
  'document_id',
  'parser_version',
  'parse_digest',
  'hash',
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
  if (value === undefined || value === null) return '—';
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

type DiffFile = ModelDiff['files'][number];

const fileTypes: Readonly<Record<string, string>> = {
  analyses: 'Результат анализа',
  'check-reports': 'Отчёт о проверках',
  'model.json': 'Сведения о модели',
};

function shortFilename(path: string) {
  const filename = path.split('/').at(-1);
  return filename && !/^[\da-f-]{24,}\.json$/iu.test(filename) ? filename : null;
}

function fileOrder(entity: EntityDiff | undefined) {
  if (!entity) return 3;
  if (entity.collection === 'checks') return 2;
  if (entity.collection === 'sources') return 1;
  return 0;
}

function fileLabel(file: DiffFile, entity: EntityDiff | undefined) {
  if (!entity)
    return fileTypes[file.path.split('/')[0]!] ?? shortFilename(file.path) ?? 'Служебные данные';
  const data = record(file.after ?? file.before);
  if (entity.collection === 'checks')
    return displayField('subject', data['subject'] ?? data['status'] ?? '');
  const text = [
    'name',
    'title',
    'original_text',
    'normalized_text',
    'quote',
    'proposal',
    'original_name',
    'code',
  ]
    .map((key) => data[key])
    .find((value) => typeof value === 'string' && value.trim());
  return typeof text === 'string' ? displayTitle(text, '', 74) : '';
}

export function RepositoryModelDiff({ diff, label }: { diff: ModelDiff; label: string }) {
  const [path, select] = useState<string>();
  const [search, setSearch] = useState('');
  const entities = new Map(
    diff.entities.map((entity) => [entity.collection + '/' + entity.id + '.json', entity]),
  );
  const files = diff.files
    .map((file) => ({ file, entity: entities.get(file.path) }))
    .sort((a, b) => fileOrder(a.entity) - fileOrder(b.entity));
  const visible = files.filter(({ file, entity }) =>
    [
      fileLabel(file, entity),
      entity && collections[entity.collection],
      changes[file.change],
      file.path,
    ]
      .join(' ')
      .toLocaleLowerCase('ru')
      .includes(search.trim().toLocaleLowerCase('ru')),
  );
  const selected = visible.find((item) => item.file.path === path) ?? visible[0];
  return (
    <section className="repository-diff" aria-label={label}>
      <h3>{label}</h3>
      {files.length > 1 && (
        <label className="diff-filter">
          Найти изменение
          <input
            type="search"
            placeholder="Название, текст или категория"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <span role="status">
            {visible.length} из {files.length}
          </span>
        </label>
      )}
      {!selected ? (
        <p>
          {files.length
            ? 'Совпадений нет. Измените запрос или очистите поиск.'
            : 'Предметных изменений относительно этой базы нет.'}
        </p>
      ) : (
        <div className="repository-comparison">
          <nav aria-label="Изменённые файлы">
            {visible.map(({ file, entity }, index) => (
              <button
                key={file.path}
                type="button"
                aria-pressed={selected.file.path === file.path}
                onClick={() => select(file.path)}
              >
                <strong>
                  {index + 1}.{' '}
                  {entity ? (collections[entity.collection] ?? entity.collection) : 'Файл'} ·{' '}
                  {changes[file.change]}
                </strong>
                <span>{fileLabel(file, entity)}</span>
                {shortFilename(file.path) &&
                  shortFilename(file.path) !== fileLabel(file, entity) && (
                    <small>{shortFilename(file.path)}</small>
                  )}
              </button>
            ))}
          </nav>
          <div key={selected.file.path}>
            {selected.entity && <EntityChange entity={selected.entity} diff={diff} />}
            {!selected.entity && (
              <article className="repository-entity-change">
                <h4>{fileLabel(selected.file, selected.entity)}</h4>
                <p>{changes[selected.file.change]}</p>
                <p>Служебные данные модели. При необходимости раскройте файл для сравнения.</p>
              </article>
            )}
            <details>
              <summary>Файл целиком</summary>
              <code>{selected.file.path}</code>
              <div className="repository-diff-values">
                <div>
                  <h4>Было</h4>
                  <pre>{selected.file.before ?? '—'}</pre>
                </div>
                <div>
                  <h4>В черновике</h4>
                  <pre>{selected.file.after ?? '—'}</pre>
                </div>
              </div>
            </details>
          </div>
        </div>
      )}
    </section>
  );
}

function EntityChange({ entity, diff }: { entity: EntityDiff; diff: ModelDiff }) {
  const { before, after } = entityRecords(diff, entity);
  const technical = entity.fields.filter(
    (field) =>
      technicalFields.has(field) ||
      (entity.collection === 'checks' &&
        !['subject', 'result', 'status', 'freshness'].includes(field)) ||
      (field === 'normalized_text' &&
        entity.fields.includes('original_text') &&
        before['original_text'] === before[field] &&
        after['original_text'] === after[field]),
  );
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
        names={entity.fields.filter((field) => !technical.includes(field))}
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
          <span>Было</span>
          <pre className={before[field] == null ? 'empty-value' : undefined}>
            {displayField(field, before[field])}
          </pre>
        </div>
        <div>
          <span>В черновике</span>
          <pre className={after[field] == null ? 'empty-value' : undefined}>
            {displayField(field, after[field])}
          </pre>
        </div>
      </div>
    </div>
  ));
}

function semanticProperties(value: unknown): Record<string, unknown> {
  const parsed = recordSchema.safeParse(value);
  return parsed.success ? parsed.data : {};
}

const fieldValues: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  category: categories,
  access_mode: {
    read: 'Чтение',
    write: 'Запись',
    read_write: 'Чтение и запись',
    not_applicable: 'Не применимо',
  },
  status: { needs_review: 'Требует проверки', accepted: 'Принято', confirmed: 'Подтверждено' },
  evidence_status: { verified: 'Подтверждена' },
  result: { passed: 'Пройдена', failed: 'Не пройдена', not_run: 'Не запускалась' },
  freshness: { current: 'Актуально', stale: 'Устарело' },
  subject: {
    'Source fragment evidence': 'Цитата из документа',
    'Architecture rules': 'Архитектурные правила',
  },
};

function displayField(field: string, value: unknown): string {
  if (typeof value !== 'string') return display(value);
  const labels = fieldValues[field];
  return labels && Object.hasOwn(labels, value) ? labels[value]! : value;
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
