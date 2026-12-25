import { TaskTitle } from '../../shared/api/scope/task-context';
import { Menu, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { Activity, useState } from 'react';
import { ModelSettings } from './model-connection';
import { FreshTask } from '../tasks/fresh-task';
import { HistoryButtons } from './history-buttons';
import type { HistoryAvailability } from './workspace-history';
import { Outlet } from 'react-router';
import { WorkspaceHeading } from './workspace-heading';
import type { WorkspaceChatContext } from './workspace-types';
import { useWorkspaceData } from './workspace-data';
import { MobileNavigation, WorkspaceNavigation } from './workspace-navigation';
import { useMobileNavigation } from './workspace-navigation-state';
import { ModelIndicator, ProjectHeading, ThemeSelect, WorkspaceGate } from './workspace-shell';
export interface WorkspaceProps {
  settings: boolean;
  canReturn: boolean;
  history: HistoryAvailability;
}

export function Workspace({ settings, canReturn, history }: WorkspaceProps) {
  const {
    scope,
    section: current,
    selection,
    projectName,
    taskTitle,
    runId,
    binding,
    chats,
    create,
    selected,
    choose,
  } = useWorkspaceData(settings);
  const section = settings ? 'settings' : current;
  const mobile = useMobileNavigation();
  const [collapsed, setCollapsed] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className={`workspace${collapsed ? ' sidebar-collapsed' : ''}`}>
      <a className="skip-link" href="#conversation">
        К основному содержимому
      </a>
      {!mobile && (
        <aside id="workspace-sidebar" className="sidebar" hidden={collapsed}>
          <WorkspaceNavigation section={section} runId={runId} />
        </aside>
      )}
      {mobile && menuOpen && (
        <MobileNavigation
          selection={selection}
          section={section}
          projectName={projectName}
          runId={runId}
          close={() => setMenuOpen(false)}
        />
      )}
      <main id="conversation" tabIndex={-1}>
        <header className="topbar">
          <MenuToggle
            mobile={mobile}
            collapsed={collapsed}
            menuOpen={menuOpen}
            toggle={() => (mobile ? setMenuOpen(true) : setCollapsed(!collapsed))}
          />
          <HistoryButtons {...history} />
          <ProjectHeading mobile={mobile} selection={selection} projectName={projectName}>
            <WorkspaceHeading section={section} title={selected?.title} />
          </ProjectHeading>
          <FreshTask selection={selection} enabled={!settings} />
          <div className="topbar-actions">
            <ModelIndicator active={settings} />
            <ThemeSelect />
          </div>
        </header>
        {settings && <ModelSettings canReturn={canReturn} />}
        <Activity mode={settings ? 'hidden' : 'visible'}>
          <WorkspaceGate
            choose={choose}
            explicit={scope.explicit}
            status={binding.status}
            empty={selection.ready && selection.allTasks.length === 0}
          >
            <TaskTitle.Provider value={taskTitle}>
              <Outlet
                context={
                  {
                    chats,
                    pending: create.isPending,
                    create: (title) => create.mutate(title),
                    error: create.error,
                  } satisfies WorkspaceChatContext
                }
              />
            </TaskTitle.Provider>
          </WorkspaceGate>
        </Activity>
      </main>
    </div>
  );
}

function MenuToggle({
  mobile,
  collapsed,
  menuOpen,
  toggle,
}: {
  mobile: boolean;
  collapsed: boolean;
  menuOpen: boolean;
  toggle: () => void;
}) {
  return mobile ? (
    <button
      type="button"
      className="shell-menu-button"
      aria-haspopup="dialog"
      aria-expanded={menuOpen}
      aria-controls="workspace-menu"
      onClick={toggle}
    >
      <Menu size={18} aria-hidden="true" />
      Меню
    </button>
  ) : (
    <button
      type="button"
      className="shell-icon-button"
      aria-controls="workspace-sidebar"
      aria-expanded={!collapsed}
      aria-label={collapsed ? 'Развернуть боковое меню' : 'Свернуть боковое меню'}
      onClick={toggle}
    >
      {collapsed ? (
        <PanelLeftOpen size={18} aria-hidden="true" />
      ) : (
        <PanelLeftClose size={18} aria-hidden="true" />
      )}
    </button>
  );
}
