import type { ReactNode } from 'react';
import { CheckSummary } from '../../shared/ui/labels/check-summary';
import type { ClarificationView } from '../../shared/api/resources/clarifications';
import { useQuery } from '@tanstack/react-query';
import { discussionOptions } from '../../shared/api/queries/discussion-queries';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useClarifications } from '../../shared/api/queries/use-clarifications';
import { readTaskOverview } from '../../shared/api/resources/overview';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { displayText } from '../../shared/ui/content/display-text';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { DiscussionHeader } from '../clarifications';
import { ProposalContext } from '../proposals';

export function ChatContext({
  chatId,
  proposalId,
  children,
}: {
  children?: ReactNode;
  chatId: string;
  proposalId: string | undefined;
}) {
  const scope = useTaskScope();
  const binding = useQuery(discussionOptions(scope, chatId));
  const runId = binding.data?.analysis_id;
  const kind = binding.data?.kind;
  if (kind === 'question') return <DiscussionHeader chatId={chatId} />;
  if (hasAnalysisScope(kind)) {
    return (
      <DiscussionHeader
        chatId={chatId}
        renderSummary={(view) => (
          <section className="surface-card chat-attention" aria-label="Контекст обсуждения">
            <h2>Контекст обсуждения</h2>
            <CheckSummary />
            {view && runId ? (
              <QuestionLinks view={view} runId={runId} />
            ) : (
              <TaskLink to="/questions">Все вопросы</TaskLink>
            )}
            {children}
          </section>
        )}
      />
    );
  }
  return (
    <div className="chat-context">
      <DiscussionHeader chatId={chatId} />
      {binding.isSuccess && !binding.data && proposalId && (
        <ProposalContext proposalId={proposalId} />
      )}
      {binding.isSuccess && (
        <section className="surface-card chat-attention" aria-label="Контекст задачи">
          <h2>Контекст задачи</h2>
          <CheckSummary />
          {runId ? <AnalysisQuestions runId={runId} /> : <CurrentTask />}
          {children}
        </section>
      )}
    </div>
  );
}

function AnalysisQuestions({ runId }: { runId: string }) {
  const query = useClarifications(runId);

  return (
    <>
      {query.isPending && <p role="status">Загружаем вопросы и риски…</p>}
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      {query.isSuccess && <QuestionLinks view={query.data} runId={runId} />}
    </>
  );
}

function QuestionLinks({ view, runId }: { view: ClarificationView; runId: string }) {
  const path = '/questions?run=' + encodeURIComponent(runId);
  const questions = view.questions.filter((q) => q.status === 'open');
  return (
    <>
      <TaskLink to={path + '&questions=all'}>Все вопросы</TaskLink>

      <p>Открытых вопросов · {questions.length}</p>
      {questions.map((q) => (
        <TaskLink key={q.id} to={path + '&question=' + q.id}>
          {q.blocking && 'Блокирующий · '}
          {displayText(q.text)}
        </TaskLink>
      ))}
      {view.risks
        .filter((r) => r.status === 'open')
        .map((r) => (
          <TaskLink key={r.id} className="chat-risk" to={path + '&tab=risks&risk=' + r.id}>
            <strong>Открытый риск допущения</strong>
            <p>{displayText(r.consequences)}</p>
            {displayText(r.mitigation)}
          </TaskLink>
        ))}
    </>
  );
}

function CurrentTask() {
  const scope = useTaskScope();
  const overview = useQuery({
    queryKey: [...taskKeys(scope.key).overview(), null],
    queryFn: () => readTaskOverview(undefined, scope.taskId),
    retry: false,
  });
  if (overview.isPending) return <p role="status">Загружаем сведения о задаче…</p>;
  if (overview.isError)
    return (
      <QueryError
        error={overview.error}
        retry={() => {
          void overview.refetch();
        }}
      />
    );
  const { task, architecture, selected_analysis: analysis } = overview.data;
  return (
    <>
      <strong className="compact-task-title">{task.title}</strong>
      {architecture && <p>Текущий черновик №{architecture.draft_version}</p>}
      {analysis ? (
        <>
          <TaskLink to={'/requirements?run=' + encodeURIComponent(analysis.id)}>
            Требования задачи
          </TaskLink>
          <AnalysisQuestions runId={analysis.id} />
        </>
      ) : (
        <TaskLink to="/questions">Все вопросы</TaskLink>
      )}
    </>
  );
}

function hasAnalysisScope(kind: string | undefined) {
  return kind === 'source' || kind === 'requirement';
}
