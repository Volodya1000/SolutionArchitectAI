import { discussionOptions } from '../../../shared/api/queries/discussion-queries';
import { sameSourceAddress, sourceAddress } from './discussion-source-address';
import { useQuery } from '@tanstack/react-query';
import { TaskLink as Link } from '../../../shared/ui/navigation/task-link';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import {
  type DiscussionBinding,
  useDiscussionApi,
} from '../../../shared/api/resources/discussions';
import { type ClarificationView } from '../../../shared/api/resources/clarifications';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { ClarificationContent } from '../clarifications';
import { RequirementSubject, SourceSubject } from './discussion-subject';
import { DiscussionVersion } from './discussion-version';
import { displayText } from '../../../shared/ui/content/display-text';
import { ReadableContent } from '../../../shared/ui/content/readable-content';

export function DiscussionHeader({ chatId }: { chatId: string }) {
  const scope = useTaskScope();
  const { href } = scope;
  const query = useQuery({
    ...discussionOptions(scope, chatId),
  });
  if (query.isError)
    return (
      <QueryError
        error={query.error}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  const subject = query.data;
  if (!subject) return null;
  if (['decision', 'model_data', 'architecture_check'].includes(subject.kind))
    return <SpecialDiscussion subject={subject} />;
  const singleSource = duplicatedSourceBacklink(subject, href);
  return (
    <aside className="discussion-context" aria-label="Предмет и источники обсуждения">
      <header className="surface-card discussion-subject">
        <strong>
          {subject.kind === 'requirement' ? 'Обсуждение требования' : 'Обсуждение источника'}
        </strong>
        {subject.version_ids.length > 1 && (
          <p className="notice">Закреплено версий: {subject.version_ids.length}</p>
        )}
        <div className="discussion-version-links">
          {subject.version_ids.map((id) => (
            <DiscussionVersion
              key={id}
              versionId={id}
              fragmentId={id === subject.version_id ? subject.fragment_id : null}
              runId={subject.analysis_id}
              {...(singleSource ? { backlink: subject.backlink } : {})}
            />
          ))}
        </div>
        <details>
          <summary>Технические сведения обсуждения</summary>
          <dl className="metadata-grid version-meta">
            <dt>Версии</dt>
            <dd>{subject.version_ids.join(', ')}</dd>
            {subject.history_id && (
              <>
                <dt>История</dt>
                <dd>{subject.history_id}</dd>
              </>
            )}
          </dl>
        </details>
        {!singleSource && (
          <Link className="text-link" to={subject.backlink}>
            Вернуться к {subject.kind === 'requirement' ? 'требованию' : 'источнику'}
          </Link>
        )}
      </header>
      <details className="discussion-details">
        <summary>Предмет, источники и уточнения</summary>
        <div className="discussion-details-content">
          <ScopedDiscussion subject={subject} />
        </div>
      </details>
    </aside>
  );
}

function SpecialDiscussion({ subject }: { subject: DiscussionBinding }) {
  if (subject.kind === 'decision') return <DecisionDiscussion subject={subject} />;
  return subject.kind === 'model_data' ? (
    <ModelDataDiscussion subject={subject} />
  ) : (
    <FormalCheckDiscussion subject={subject} />
  );
}

function FormalCheckDiscussion({ subject }: { subject: DiscussionBinding }) {
  const scope = useTaskScope();
  const context = subject.architecture_check;
  if (!context) return <p role="alert">Закреплённый контекст проверки недоступен.</p>;
  const outcomes: Readonly<Record<string, string>> = {
    passed: 'Пройдено',
    violation: 'Нарушение',
    not_applicable: 'Не применимо',
    not_checked: 'Не проверено',
  };
  return (
    <aside className="discussion-context" aria-label="Предмет и источники обсуждения">
      <header className="surface-card discussion-subject">
        <strong>Обсуждение формальной проверки</strong>
        <p>{displayText(context.check.title)}</p>
        <p>
          {context.source.kind === 'draft'
            ? `Черновик №${context.source.version}`
            : 'Закреплённая опубликованная редакция'}{' '}
          · {outcomes[context.check.outcome]}
        </p>
        <p className="notice">
          Замечание и предмет закреплены за выбранным снимком. Сообщения не изменяют результат
          проверки или модель.
        </p>
        <Link className="text-link" to={subject.backlink}>
          Вернуться к проверке выбранной редакции
        </Link>
        <details>
          <summary>Основание и источники проверки</summary>
          <ReadableContent text={context.check.basis} />
          <ReadableContent text={context.check.details} />
          {context.check.subjects.map((item) =>
            item.model_href ? (
              <p key={`${item.kind}:${item.id}`}>
                <Link to={item.model_href}>{displayText(item.name)}</Link>
              </p>
            ) : (
              <p key={`${item.kind}:${item.id}`}>{displayText(item.name)} · Не включён в вид</p>
            ),
          )}
          {context.check.sources.map((source) => (
            <div key={source.id}>
              {source.quote && <ReadableContent text={source.quote} />}
              {source.view_url && (
                <a href={scope.href(source.view_url)} target="_blank" rel="noreferrer">
                  Открыть источник · {displayText(source.locator)}
                </a>
              )}
            </div>
          ))}
        </details>
        <details>
          <summary>Технические сведения обсуждения</summary>
          <p>Запуск: {context.run_id}</p>
          <p>Проверка: {context.check.id}</p>
          <p>SHA-256 модели: {context.model_digest}</p>
          <pre>{JSON.stringify(context.source, null, 2)}</pre>
        </details>
      </header>
    </aside>
  );
}

function ModelDataDiscussion({ subject }: { subject: DiscussionBinding }) {
  const source = subject.model_source;
  if (!source) return <p role="alert">Закреплённая редакция обсуждения недоступна.</p>;
  return (
    <aside className="discussion-context" aria-label="Предмет и источники обсуждения">
      <header className="surface-card discussion-subject">
        <strong>
          {subject.model_design_scope === 'interactions'
            ? 'Обсуждение взаимодействий'
            : 'Обсуждение данных и потоков'}
        </strong>
        <p>{displayText(subject.title).replaceAll('_', ' ')}</p>
        <p>
          {source?.kind === 'draft'
            ? `Черновик №${source.version}`
            : 'Закреплённая опубликованная редакция'}
        </p>
        <p className="notice">
          Свойства и источники закреплены за выбранной редакцией. Изменения модели проходят
          отдельное предложение.
        </p>
        <Link className="text-link" to={subject.backlink}>
          {subject.model_design_scope === 'interactions'
            ? 'Вернуться к взаимодействиям выбранной редакции'
            : 'Вернуться к данным выбранной редакции'}
        </Link>
        <details>
          <summary>Технические сведения обсуждения</summary>
          <p>Предмет: {subject.model_subject_id}</p>
          <p>Вид: {subject.model_view_id}</p>
          <pre>{JSON.stringify(source, null, 2)}</pre>
        </details>
      </header>
    </aside>
  );
}

function DecisionDiscussion({ subject }: { subject: DiscussionBinding }) {
  return (
    <aside className="discussion-context" aria-label="Предмет и источники обсуждения">
      <header className="surface-card discussion-subject">
        <strong>Обсуждение решения</strong>
        <p>Черновик №{subject.draft_version}</p>
        <p className="notice">Сообщения обсуждения не изменяют статус принятого решения.</p>
        <Link className="text-link" to={subject.backlink}>
          Вернуться к решению и основаниям
        </Link>
      </header>
    </aside>
  );
}

function ScopedDiscussion({ subject }: { subject: DiscussionBinding }) {
  const { key: scopeKey } = useTaskScope();
  const { readDiscussionClarifications } = useDiscussionApi();
  const query = useQuery({
    queryKey: [...scopeKey, 'discussion-clarifications', subject.chat_id],
    queryFn: () => readDiscussionClarifications(subject.chat_id),
    retry: false,
    refetchInterval: 2000,
  });
  return (
    <>
      {query.isPending && <p role="status">Загружаем контекст обсуждения…</p>}
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      {(subject.kind === 'source' || query.isSuccess) && (
        <BoundSubject subject={subject} view={query.data ?? null} />
      )}
      {query.data && (query.data.questions.length > 0 || query.data.risks.length > 0) && (
        <ClarificationContent view={query.data} />
      )}
    </>
  );
}

function BoundSubject({
  subject,
  view,
}: {
  subject: DiscussionBinding;
  view: ClarificationView | null;
}) {
  if (subject.kind === 'requirement')
    return subject.analysis_id && subject.requirement_id ? (
      <RequirementSubject
        key={`${subject.analysis_id}:${subject.requirement_id}`}
        runId={subject.analysis_id}
        requirementId={subject.requirement_id}
        requirements={view?.requirements ?? []}
      />
    ) : (
      <p role="alert">Привязка требования недоступна.</p>
    );
  return subject.version_id && subject.fragment_id ? (
    <SourceSubject
      key={`${subject.version_id}:${subject.fragment_id}`}
      versionId={subject.version_id}
      fragmentId={subject.fragment_id}
      runId={subject.analysis_id}
    />
  ) : (
    <p role="alert">Привязка источника недоступна.</p>
  );
}

function duplicatedSourceBacklink(
  subject: DiscussionBinding,
  href: (path: string) => string,
): boolean {
  if (subject.kind !== 'source' || subject.version_ids.length !== 1 || subject.version_id === null)
    return false;
  if (subject.version_ids[0] !== subject.version_id) return false;
  return sameSourceAddress(
    href(subject.backlink),
    href(sourceAddress(subject.version_id, subject.fragment_id, subject.analysis_id)),
  );
}
