import { ArrowLeft, History, Layers3 } from 'lucide-react';
import { useSearchParams } from 'react-router';
import { TaskLink } from '../../shared/ui/task-link';
import { memoryAddress, memoryChat, memoryVersion } from './memory-address';
import './styles.css';

export function TaskMemoryLink({ chatId }: { chatId: string }) {
  return (
    <div className="task-memory-entry">
      <div>
        <strong>
          <History size={16} aria-hidden="true" /> Память задачи
        </strong>
        <p>Решения из всех обсуждений, их причины и закреплённые источники.</p>
      </div>
      <TaskLink to={memoryAddress(undefined, undefined, chatId)}>
        <Layers3 size={16} aria-hidden="true" /> Открыть решения и основания
      </TaskLink>
    </div>
  );
}

export function DecisionReturn() {
  const [search] = useSearchParams();
  const id = memoryChat(search.get('decision'));
  const version = memoryVersion(search.get('decisionVersion'));
  if (!id || version === undefined) return null;
  return (
    <nav className="decision-return" aria-label="Возврат к основанию">
      <TaskLink to={memoryAddress(id, version, memoryChat(search.get('chat')))}>
        <ArrowLeft size={16} aria-hidden="true" /> Вернуться к решению · Черновик №{version}
      </TaskLink>
    </nav>
  );
}
