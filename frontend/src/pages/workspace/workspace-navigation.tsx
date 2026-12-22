import { TaskPicker } from '../tasks/task-picker';
import type { TaskSelection } from '../tasks/task-selection';
import {
  GitBranch,
  ShieldCheck,
  SlidersHorizontal,
  Files,
  Boxes,
  Package,
  LayoutGrid,
  Layers3,
  ListChecks,
  GitPullRequest,
  MessageSquare,
  CircleHelp,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { resultLocation } from '../../features/requirements/result-location';
import type { WorkspaceSection } from './workspace-types';

type NavigationProps = {
  section: WorkspaceSection;
  projectName?: string;
  selection?: TaskSelection;
  runId?: string | undefined;
  onNavigate?: (() => void) | undefined;
};

export function WorkspaceNavigation({
  section,
  projectName,
  runId,
  onNavigate,
  selection,
}: NavigationProps) {
  const location = useLocation();
  const query = runId ? `?run=${encodeURIComponent(runId)}` : '';
  return (
    <>
      <Link className="brand" to={`/${query}`} onClick={onNavigate}>
        <span className="brand-icon">
          <Layers3 size={23} aria-hidden="true" />
        </span>
        <span>
          SolutionArchitect<em>AI</em>
        </span>
      </Link>
      {selection ? (
        <TaskPicker selection={selection} closeMenu={onNavigate} />
      ) : projectName ? (
        <div className="project-name">
          <strong>{projectName}</strong>
        </div>
      ) : null}
      <WorkspaceLinks section={section} query={query} onNavigate={onNavigate} />
      <div className="sidebar-footer">
        <Link
          className="workspace-link"
          to="/model-settings"
          state={location.key}
          aria-current={section === 'settings' ? 'page' : undefined}
          onClick={(event) => {
            if (section === 'settings') event.preventDefault();
            onNavigate?.();
          }}
        >
          <SlidersHorizontal size={17} aria-hidden="true" />
          Настройки моделей
        </Link>
      </div>
    </>
  );
}

function WorkspaceLinks({
  section,
  query,
  onNavigate,
}: {
  section: WorkspaceSection;
  query: string;
  onNavigate: (() => void) | undefined;
}) {
  const [search] = useSearchParams();
  const { hash, pathname } = useLocation();
  const artifacts =
    section === 'artifacts' ||
    pathname.endsWith('/artifacts') ||
    (section === 'overview' && hash === '#overview-artifacts');
  const questions = resultLocation(search, hash).tab === 'clarifications';
  const questionQuery = new URLSearchParams(query);
  questionQuery.set('tab', 'clarifications');
  questionQuery.set('questions', 'open');
  return (
    <nav aria-label="Рабочее пространство" className="workspace-navigation">
      <NavigationLink
        to={`/${query}`}
        icon={LayoutGrid}
        active={section === 'overview' && !artifacts}
        onNavigate={onNavigate}
      >
        Обзор проектирования
      </NavigationLink>
      <p className="navigation-label">Требования и решения</p>
      <NavigationLink
        to={`/documents${query}`}
        icon={Files}
        active={section === 'documents'}
        onNavigate={onNavigate}
      >
        Документы
      </NavigationLink>
      <NavigationLink
        to={`/requirements${query}`}
        icon={ListChecks}
        active={section === 'requirements' && !questions}
        onNavigate={onNavigate}
      >
        Требования
      </NavigationLink>
      <NavigationLink
        to={`/questions?${questionQuery.toString()}`}
        icon={CircleHelp}
        active={section === 'questions' || (section === 'requirements' && questions)}
        onNavigate={onNavigate}
      >
        Вопросы
      </NavigationLink>
      <NavigationLink
        to={`/chats${query}`}
        icon={MessageSquare}
        active={section === 'chat'}
        onNavigate={onNavigate}
      >
        Обсуждения
      </NavigationLink>
      <p className="navigation-label">Архитектура</p>
      <NavigationLink
        to={`/proposals${query}`}
        icon={GitPullRequest}
        active={section === 'proposals'}
        onNavigate={onNavigate}
      >
        Проектирование
      </NavigationLink>
      <NavigationLink
        to={`/model${query}`}
        icon={Boxes}
        active={section === 'model'}
        onNavigate={onNavigate}
      >
        Модель и схемы
      </NavigationLink>
      <NavigationLink
        to="/decisions"
        icon={Layers3}
        active={section === 'decisions'}
        onNavigate={onNavigate}
      >
        Решения и основания
      </NavigationLink>
      <NavigationLink
        to="/checks"
        icon={ShieldCheck}
        active={section === 'checks'}
        onNavigate={onNavigate}
      >
        Проверки
      </NavigationLink>
      <NavigationLink
        to={`/repository${query}`}
        icon={GitBranch}
        active={section === 'repository'}
        onNavigate={onNavigate}
      >
        Публикация и репозиторий
      </NavigationLink>
      <NavigationLink
        to={`/artifacts${query}`}
        icon={Package}
        active={artifacts}
        onNavigate={onNavigate}
      >
        Итоговые артефакты
      </NavigationLink>
    </nav>
  );
}

function NavigationLink({
  to,
  icon: Icon,
  active,
  current = 'page',
  onNavigate,
  children,
}: {
  to: string;
  icon: LucideIcon;
  active: boolean;
  current?: 'page' | 'location';
  onNavigate: (() => void) | undefined;
  children: ReactNode;
}) {
  return (
    <Link
      className="workspace-link"
      to={to}
      aria-current={active ? current : undefined}
      onClick={onNavigate}
    >
      <Icon size={17} aria-hidden="true" />
      {children}
    </Link>
  );
}

export function MobileNavigation({
  close,
  ...navigation
}: NavigationProps & { close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      id="workspace-menu"
      className="mobile-menu"
      aria-labelledby="mobile-menu-title"
      onClose={close}
    >
      <div className="mobile-menu-heading">
        <h2 id="mobile-menu-title">Меню</h2>
        <button
          className="shell-icon-button"
          type="button"
          aria-label="Закрыть меню"
          onClick={() => dialog.current?.close()}
        >
          <X size={20} aria-hidden="true" />
        </button>
      </div>
      <WorkspaceNavigation {...navigation} onNavigate={() => dialog.current?.close()} />
    </dialog>
  );
}
