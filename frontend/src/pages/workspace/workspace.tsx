import { TaskTitle } from '../../shared/api/scope/task-context';
import { Menu, PanelLeftClose, PanelLeftOpen } from 'lucide-react';
import { useState } from 'react';
import { Outlet } from 'react-router';
import { WorkspaceHeading } from './workspace-heading';
import type { WorkspaceChatContext } from './workspace-types';
import { useWorkspaceData } from './workspace-data';
import { MobileNavigation, WorkspaceNavigation } from './workspace-navigation';
import { useMobileNavigation } from './workspace-navigation-state';
import { ModelIndicator, ProjectHeading, ThemeSelect, WorkspaceGate } from './workspace-shell';
export function Workspace() {
  const {
    scope,
    section,
    selection,
    projectName,
    taskTitle,
    runId,
    binding,
    chats,
    create,
    selected,
    choose,
  } = useWorkspaceData();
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
          {mobile ? (
            <button
              type="button"
              className="shell-menu-button"
              aria-haspopup="dialog"
              aria-expanded={menuOpen}
              aria-controls="workspace-menu"
              onClick={() => setMenuOpen(true)}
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
              onClick={() => setCollapsed(!collapsed)}
            >
              {collapsed ? (
                <PanelLeftOpen size={18} aria-hidden="true" />
              ) : (
                <PanelLeftClose size={18} aria-hidden="true" />
              )}
            </button>
          )}
          <ProjectHeading mobile={mobile} selection={selection} projectName={projectName}>
            <WorkspaceHeading section={section} title={selected?.title} />
          </ProjectHeading>
          <div className="topbar-actions">
            <ModelIndicator />
            <ThemeSelect />
          </div>
        </header>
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
      </main>
    </div>
  );
}
