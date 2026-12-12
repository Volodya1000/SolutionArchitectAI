import { useLocation, useSearchParams, Link } from 'react-router';
import { useTaskScope } from '../../api/scope/task-context';
import type { MouseEvent, ReactNode } from 'react';
import { isRegisterReturn, readSourceReturn, saveSourceReturn } from './source-return-state';

export function SourceLink({
  to,
  selection,
  children,
}: {
  to: string;
  selection: { id: string; label: string };
  children: ReactNode;
}) {
  const scope = useTaskScope();
  const location = useLocation();
  const address = location.pathname + location.search;
  const isRegister = location.pathname === scope.href('/requirements');
  function remember(event: MouseEvent<HTMLAnchorElement>) {
    const register = event.currentTarget.closest('[data-source-register]');
    const content = event.currentTarget.closest('.workspace-content');
    saveSourceReturn(address, {
      ...selection,
      top: register?.scrollTop ?? 0,
      left: register?.scrollLeft ?? 0,
      contentTop: content?.scrollTop ?? 0,
    });
  }
  return (
    <Link
      className="text-link"
      to={scope.href(isRegister ? `${to}&returnTo=${encodeURIComponent(address)}` : to)}
      onClick={isRegister ? remember : undefined}
    >
      {children}
    </Link>
  );
}

export function SourceReturnLink() {
  const [search] = useSearchParams();
  const scope = useTaskScope();
  const address = search.get('returnTo');
  if (!address || !isRegisterReturn(address, scope.href('/requirements'))) return null;
  const saved = readSourceReturn(address);
  return (
    <div className="notice">
      {saved && <p>Проверяем требование: {saved.label}</p>}
      <Link className="text-link" to={address}>
        Вернуться к требованию
      </Link>
    </div>
  );
}
