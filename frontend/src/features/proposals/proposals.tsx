import { useContext } from 'react';
import { TaskTitle } from '../../shared/api/scope/task-context';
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
        <div>
          <p className="eyebrow">Архитектура</p>
          <h1 id="proposals-title">Предложения</h1>
          <p>
            {useContext(TaskTitle) ?? 'Основание, варианты решений и изменения текущего черновика.'}
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => {
            void index.refetch();
          }}
        >
          Обновить список
        </Button>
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
  const targeted = search.has('run') || search.has('chat');
  const empty = index.isSuccess && index.data.length === 0;
  if (targeted || empty)
    return (
      <>
        <ArchitectureEntry />
        <ProposalHistory index={index} />
      </>
    );
  return (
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
      {creating && (
        <div id="proposal-creation" role="region" aria-label="Подготовка предложения">
          <ArchitectureEntry />
        </div>
      )}
    </>
  );
}
