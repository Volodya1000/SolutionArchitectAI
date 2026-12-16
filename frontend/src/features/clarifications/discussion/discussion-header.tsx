import { RequirementRefinementReview } from './requirement-refinement';
import { QuestionContext } from './question-context';
import type { ReactNode } from 'react';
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

type Summary = { renderSummary?: (view: ClarificationView | null) => ReactNode };
export function DiscussionHeader({ chatId, ...summary }: { chatId: string } & Summary) {
  const scope = useTaskScope();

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
  if (subject.question) return <QuestionContext subject={subject} question={subject.question} />;
  if (subject.assumption)
    return <QuestionContext subject={subject} question={subject.assumption} />;
  if (subject.kind === 'decision') return <DecisionDiscussion subject={subject} />;
  if (subject.kind === 'model_data') return <ModelDataDiscussion subject={subject} />;
  return <EvidenceDiscussion subject={subject} {...summary} />;
}

function EvidenceDiscussion({ subject, ...summary }: { subject: DiscussionBinding } & Summary) {
  const { href } = useTaskScope();
  const singleSource = duplicatedSourceBacklink(subject, href);
  return (
    <aside className="chat-context discussion-context" aria-label="Предмет и источники обсуждения">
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
      <ScopedDiscussion subject={subject} {...summary} />
      {subject.kind === 'requirement' && <RequirementRefinementReview chatId={subject.chat_id} />}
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

function hasClarifications(view: ClarificationView | null | undefined): view is ClarificationView {
  return Boolean(view && (view.questions.length > 0 || view.risks.length > 0));
}

function ScopedDiscussion({ subject, renderSummary }: { subject: DiscussionBinding } & Summary) {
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
      <details className="discussion-details">
        <summary>Предмет, источники и уточнения</summary>
        <div className="discussion-details-content">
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
          {hasClarifications(query.data) && <ClarificationContent view={query.data} />}
        </div>
      </details>
      {query.isSuccess && renderSummary?.(query.data)}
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
