import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { useReturnPoint } from '../../../shared/ui/navigation/use-return-point';

export function PreviousProposalLink({ source, parent }: { source: string; parent: string }) {
  const { ref, remember } = useReturnPoint<HTMLAnchorElement>('previous-proposal-' + source);
  return (
    <TaskLink ref={ref} onClick={remember} className="text-link" to={'/proposals/' + parent}>
      Открыть предыдущий вариант
    </TaskLink>
  );
}
