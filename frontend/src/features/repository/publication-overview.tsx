import type { ModelDiff } from '../../shared/api/generated/types.gen';
import { publicationReceipt } from '../../shared/api/resources/publications';
import type { RepositoryHistory } from '../../shared/api/resources/repository';
import { RepositoryDiffSummary } from './model-diff';

type Draft = RepositoryHistory['drafts'][number];
type Category = Record<ModelDiff['entities'][number]['change'], number>;

const categories: Readonly<Record<string, string>> = {
  objects: 'Объекты',
  relationships: 'Связи',
  requirements: 'Требования',
  rules: 'Правила',
  sources: 'Источники',
  decisions: 'Решения',
  checks: 'Проверки',
  views: 'Представления',
};

function groupChanges(diff: ModelDiff) {
  const groups = new Map<string, Category>();
  const total: Category = { added: 0, changed: 0, deleted: 0 };
  for (const change of diff.entities) {
    const category = categories[change.collection] ?? 'Другие элементы модели';
    const totals = groups.get(category) ?? { added: 0, changed: 0, deleted: 0 };
    totals[change.change] += 1;
    total[change.change] += 1;
    groups.set(category, totals);
  }
  return { groups: [...groups], total };
}

function describe(group: Category) {
  return [
    group.added && 'Добавлено ' + group.added,
    group.changed && 'Изменено ' + group.changed,
    group.deleted && 'Удалено ' + group.deleted,
  ]
    .filter(Boolean)
    .join(' · ');
}

export function PublicationChanges({ diff }: { diff: ModelDiff }) {
  if (diff.entities.length <= 3) return <RepositoryDiffSummary diff={diff} />;
  const { groups, total } = groupChanges(diff);
  const list = (
    <ul aria-label="Изменения по категориям" className="publication-categories">
      {groups.map(([label, counts]) => (
        <li key={label}>
          <strong>{label}</strong>
          <span>{describe(counts)}</span>
        </li>
      ))}
    </ul>
  );
  if (groups.length <= 3) return list;
  return (
    <details>
      <summary>По категориям · {describe(total)}</summary>
      {list}
    </details>
  );
}

function origin(history: RepositoryHistory, draft: Draft) {
  if (!draft.base_head) return 'Без привязки к ветке';
  const publication = history.publications.find(
    (item) => publicationReceipt(item.operation)?.commit_sha === draft.base_head,
  );
  if (publication) return 'На основе публикации №' + String(publication.operation.draft_version);
  if (history.status.binding.base_main_sha === draft.base_head) return 'На основе main';
  return 'На основе рабочей ветки';
}

export function DraftMetadata({ draft, history }: { draft: Draft; history: RepositoryHistory }) {
  return (
    <span className="repository-draft-meta">
      <time dateTime={draft.created_at}>{new Date(draft.created_at).toLocaleString('ru-RU')}</time>
      {' · '}
      {draft.author_name} · {origin(history, draft)}
    </span>
  );
}

function BranchTitle({ history }: { history: RepositoryHistory }) {
  const { branch_ref: ref, task_id: id } = history.status.binding;
  if (!ref?.endsWith('-' + id)) return null;
  const name = ref.slice(0, -1 - id.length).replace(/^refs\/heads\/task\//u, '');
  return <> «{name}»</>;
}

export function PublicationOverview({
  history,
  draft,
  diff,
}: {
  history: RepositoryHistory;
  draft: Draft;
  diff: ModelDiff;
}) {
  return (
    <div role="group" aria-label="Что изменится при публикации" className="publication-overview">
      <p>
        <strong>Черновик №{draft.version}</strong> ·{' '}
        <DraftMetadata history={history} draft={draft} />
      </p>
      <p>
        Вся модель этой редакции сохранится отдельным коммитом в рабочей Git-ветке задачи
        <BranchTitle history={history} />. Основная ветка main и сохранённые черновики останутся без
        изменений.
      </p>
      <PublicationChanges diff={diff} />
    </div>
  );
}
