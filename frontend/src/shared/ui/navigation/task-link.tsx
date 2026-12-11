import { Link, type LinkProps } from 'react-router';
import { useTaskScope } from '../../api/scope/task-context';

export function TaskLink({ to, ...props }: LinkProps) {
  const scope = useTaskScope();
  return <Link {...props} to={typeof to === 'string' ? scope.href(to) : to} />;
}
