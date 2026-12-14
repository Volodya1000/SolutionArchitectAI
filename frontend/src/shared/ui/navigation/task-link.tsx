import type { ComponentProps } from 'react';
import { Link } from 'react-router';
import { useTaskScope } from '../../api/scope/task-context';

export function TaskLink({ to, ...props }: ComponentProps<typeof Link>) {
  const scope = useTaskScope();
  return <Link {...props} to={typeof to === 'string' ? scope.href(to) : to} />;
}
