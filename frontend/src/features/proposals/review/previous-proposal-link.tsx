import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { useReturnPoint } from '../../../shared/ui/navigation/use-return-point';

export function PreviousProposalLink({ source, parent }: { source: string; parent: string }) {
  const id = 'previous-proposal-' + source;
  const { ref, remember } = useReturnPoint<HTMLAnchorElement>(id);
  return (
    <TaskLink
      ref={ref}
      id={id}
      data-history-focus=""
      onClick={remember}
      className="text-link"
      to={'/proposals/' + parent}
    >
      Открыть предыдущий вариант
    </TaskLink>
  );
}
