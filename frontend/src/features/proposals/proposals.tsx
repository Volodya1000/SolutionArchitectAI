import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { proposalIndexOptions } from '../../shared/api/queries/workspace-queries';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { ArchitectureEntry } from './architecture-entry';
import { ProposalHistory, ProposalOrigin, type ProposalIndexQuery } from './proposal-history';
import { ProposalCard } from './review/proposal-card';
export function Proposals() {
  const { taskId, key } = useTaskScope();
  const { proposalId } = useParams();
  const index = useQuery({
    ...proposalIndexOptions(key, taskId),
  });
  return (
    <section className="workspace-content proposals-page" aria-labelledby="proposals-title">
      <div className="proposals-heading">
        <h1 id="proposals-title">Проектирование архитектуры</h1>
        {index.isFetching && <p role="status">Проверяем предложения…</p>}
      </div>
      {proposalId ? (
        <>
          <TaskLink to="/proposals">Все предложения задачи</TaskLink>
          <ProposalOrigin items={index.data} proposalId={proposalId} />
          <ProposalCard key={proposalId} taskId={taskId} messageId={proposalId} standalone />
        </>
      ) : (
        <ProposalWorkspace index={index} />
      )}
    </section>
  );
}

function ProposalWorkspace({ index }: { index: ProposalIndexQuery }) {
  const [search] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const targeted = ['run', 'chat', 'rebuildChat'].some((parameter) => search.has(parameter));
  const empty = index.isSuccess && index.data.length === 0;
  const historyFirst = !targeted && !empty;
  // Creating a discussion updates the URL. Keep the entry mounted so its
  // pending one-shot architecture request survives that navigation.
  return (
    <>
      {historyFirst && (
        <>
          <ProposalHistory index={index} />
          <Button
            variant="outline"
            aria-expanded={creating}
            aria-controls="proposal-creation"
            onClick={() => setCreating(!creating)}
          >
            {creating ? 'Скрыть подготовку' : 'Подготовить новое предложение'}
          </Button>
        </>
      )}
      {(!historyFirst || creating) && (
        <div
          id="proposal-creation"
          className="proposal-preparation"
          role="region"
          aria-label="Подготовка предложения"
        >
          <ArchitectureEntry />
        </div>
      )}
      {targeted && !empty && <ProposalHistory index={index} />}
    </>
  );
}
