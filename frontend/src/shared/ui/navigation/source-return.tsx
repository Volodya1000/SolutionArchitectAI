import { useLocation, useSearchParams, useNavigate, Link } from 'react-router';
import { sameDisplayText } from '../content/display-text';
import { useTaskScope } from '../../api/scope/task-context';
import type { MouseEvent, ReactNode } from 'react';
import {
  isRegisterReturn,
  readSourceReturn,
  saveSourceReturn,
  registerReturnAddress,
} from './source-return-state';

export function SourceLink({
  to,
  selection,
  runId,
  onPreview,
  children,
}: {
  to: string;
  selection: { id: string; label: string };
  runId: string;
  onPreview?: (trigger: HTMLAnchorElement) => void;
  children: ReactNode;
}) {
  const scope = useTaskScope();
  const location = useLocation();
  const navigate = useNavigate();
  const address = registerReturnAddress(location.pathname, location.search, runId, selection.id);
  const isRegister = location.pathname === scope.href('/requirements');
  const target = scope.href(isRegister ? `${to}&returnTo=${encodeURIComponent(address)}` : to);
  async function open(event: MouseEvent<HTMLAnchorElement>) {
    if (!plainActivation(event)) return;
    event.preventDefault();
    if (onPreview) {
      onPreview(event.currentTarget);
      return;
    }
    const register = event.currentTarget.closest('[data-source-register]');
    const content = event.currentTarget.closest('.workspace-content');
    saveSourceReturn(address, {
      ...selection,
      top: register?.scrollTop ?? 0,
      left: register?.scrollLeft ?? 0,
      contentTop: content?.scrollTop ?? 0,
    });
    await navigate(address, { replace: true, preventScrollReset: true });
    await navigate(target);
  }
  return (
    <Link
      className="text-link"
      to={target}
      aria-haspopup={onPreview ? 'dialog' : undefined}
      onClick={
        isRegister || onPreview
          ? (event) => {
              void open(event);
            }
          : undefined
      }
    >
      {children}
    </Link>
  );
}

function plainActivation(event: MouseEvent<HTMLAnchorElement>): boolean {
  return event.button === 0 && !(event.ctrlKey || event.metaKey || event.altKey || event.shiftKey);
}

export function SourceReturnLink({ fragmentText }: { fragmentText?: string | undefined } = {}) {
  const [search] = useSearchParams();
  const scope = useTaskScope();
  const address = search.get('returnTo');
  if (!address || !isRegisterReturn(address, scope.href('/requirements'))) return null;
  const saved = readSourceReturn(address);
  return (
    <div className="notice">
      {saved && (!fragmentText || !sameDisplayText(saved.label, fragmentText)) && (
        <p>Проверяем требование: {saved.label}</p>
      )}
      <Link className="text-link" to={address}>
        Вернуться к требованию
      </Link>
    </div>
  );
}
