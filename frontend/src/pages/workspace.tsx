import { useTaskSelection, type TaskSelection } from './task-selection';
import { TaskPicker } from './task-picker';
import { readTaskBinding } from '../shared/api/tasks';
import { defaultTaskId } from '../shared/api/task-address';
import { useTaskNavigate } from '../shared/api/task-context';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Menu, PanelLeftClose, PanelLeftOpen, SunMoon } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { useLocation, useParams } from 'react-router';
import { z } from 'zod';
import { chatSchema, modelStatusSchema, request, themeSchema } from '../shared/api/client';
import { useTaskScope } from '../shared/api/task-context';
import { reconcileChats } from '../shared/api/chat-metadata';
import { useTheme } from '../shared/ui/theme-context';
import { WorkspaceContent, WorkspaceHeading, type WorkspaceSection } from './workspace-content';
import { MobileNavigation, WorkspaceNavigation } from './workspace-navigation';
import { useMobileNavigation } from './workspace-navigation-state';
import { useWorkspaceContext } from './workspace-overview-cache';

function useWorkspaceData() {
  const scope = useTaskScope();
  const { key: scopeKey, request } = scope;
  const { chatId } = useParams();
  const location = useLocation();
  const section = workspaceSection(location.pathname);
  const navigate = useTaskNavigate();
  const client = useQueryClient();
  const selection = useTaskSelection();
  const context = useWorkspaceContext();
  const projectName = selection.project?.title ?? context.projectName;
  const runId = context.runId;
  const binding = useQuery({
    queryKey: [...scopeKey, 'binding'],
    queryFn: () => readTaskBinding(scope.taskId),
    enabled: scope.explicit,
    retry: false,
  });
  useEffect(() => {
    if (
      !scope.explicit &&
      location.pathname === '/' &&
      selection.ready &&
      selection.allTasks.length === 1 &&
      selection.allTasks[0]?.binding.task_id !== defaultTaskId
    ) {
      void navigate(`/tasks/${selection.allTasks[0]?.binding.task_id}`, { replace: true });
    }
  }, [scope.explicit, location.pathname, selection.ready, selection.allTasks, navigate]);
  const chats = useQuery({
    queryKey: [...scopeKey, 'chats'],
    enabled: section === 'chat' && (!scope.explicit || binding.isSuccess),
    refetchInterval: (query) =>
      !chatId && query.state.data?.some((chat) => ['pending', 'running'].includes(chat.title_state))
        ? 1000
        : false,
    queryFn: () => request('/chats', z.array(chatSchema)),
    structuralSharing: (current, incoming) =>
      reconcileChats(
        current as z.infer<typeof chatSchema>[] | undefined,
        incoming as z.infer<typeof chatSchema>[],
      ),
  });
  const create = useMutation({
    mutationFn: (title?: string) =>
      request('/chats', chatSchema, {
        method: 'POST',
        body: JSON.stringify(title ? { title } : {}),
      }),
    onSuccess: async (chat) => {
      await client.invalidateQueries({ queryKey: [...scopeKey, 'chats'] });
      await navigate(`/chats/${chat.id}`);
    },
  });
  useEffect(() => {
    if (section === 'chat' && !chatId) {
      void client.refetchQueries({ queryKey: [...scopeKey, 'chats'] }, { cancelRefetch: false });
    }
  }, [client, section, chatId, scopeKey]);
  const selected = chats.data?.find((chat) => chat.id === chatId);
  return {
    scope,
    section,
    chatId,
    selection,
    projectName,
    runId,
    binding,
    chats,
    create,
    selected,
    choose: needsSelection(
      scope.explicit,
      location.pathname,
      selection.ready,
      selection.current !== undefined,
    ),
  };
}

export function Workspace() {
  const {
    scope,
    section,
    chatId,
    selection,
    projectName,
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
          <WorkspaceContent
            section={section}
            chatId={chatId}
            chats={chats}
            pending={create.isPending}
            create={(title) => create.mutate(title)}
            error={create.error}
          />
        </WorkspaceGate>
      </main>
    </div>
  );
}

function workspaceSection(path: string): WorkspaceSection {
  path = path.replace(/^\/tasks\/[^/]+/, '') || '/';
  const sections: Readonly<Record<string, WorkspaceSection>> = {
    '': 'overview',
    repository: 'repository',
    decisions: 'decisions',
    proposals: 'proposals',
    model: 'model',
    documents: 'documents',
    requirements: 'requirements',
    questions: 'questions',
  };
  return sections[path.split('/')[1] ?? ''] ?? 'chat';
}

function ProjectHeading({
  mobile,
  selection,
  projectName,
  children,
}: {
  mobile: boolean;
  selection: TaskSelection;
  projectName: string;
  children: ReactNode;
}) {
  return (
    <>
      {!mobile && <TaskPicker selection={selection} projectName={projectName} />}
      <div className="workspace-heading">
        {mobile && <span className="breadcrumb">{projectName}</span>}
        {children}
      </div>
    </>
  );
}

function ThemeSelect() {
  const theme = useTheme();
  return (
    <div className="theme-control">
      <SunMoon size={17} aria-hidden="true" />
      <label className="sr-only" htmlFor="theme">
        Тема
      </label>
      <select
        id="theme"
        value={theme.theme}
        onChange={(event) => theme.setTheme(themeSchema.parse(event.target.value))}
      >
        <option value="light">Светлая</option>
        <option value="dark">Тёмная</option>
        <option value="system">Системная</option>
      </select>
      {theme.savingFailed && (
        <p className="theme-notice notice" role="status">
          Выбор сохранён на устройстве. Серверная настройка недоступна.
        </p>
      )}
    </div>
  );
}

function ModelIndicator() {
  const { key: scopeKey } = useTaskScope();
  const status = useQuery({
    queryKey: [...scopeKey, 'model'],
    queryFn: () => request('/model', modelStatusSchema),
    retry: false,
    refetchInterval: 30000,
  });
  const label = status.isPending
    ? 'Проверяем API модели…'
    : status.data?.available
      ? status.data.model
      : 'Модель недоступна';
  return (
    <span className="local-badge" role="status">
      <span />
      {label}
    </span>
  );
}

function WorkspaceGate({
  choose,
  explicit,
  status,
  empty,
  children,
}: {
  choose: boolean;
  explicit: boolean;
  status: 'pending' | 'error' | 'success';
  empty: boolean;
  children: ReactNode;
}) {
  if (explicit && status === 'pending')
    return (
      <p role="status" className="workspace-content">
        Загружаем задачу…
      </p>
    );
  if (explicit && status === 'error')
    return (
      <section className="workspace-content">
        <h1>Задача недоступна</h1>
        <p>Выберите доступную задачу в меню проекта.</p>
      </section>
    );
  if (empty)
    return (
      <section className="workspace-content">
        <h1>Нет доступных задач</h1>
        <p>Выберите проект в меню и создайте задачу, если у вас есть право записи.</p>
      </section>
    );
  if (choose)
    return (
      <section className="workspace-content">
        <h1>Выберите проект и задачу</h1>
        <p>Откройте меню проекта, чтобы начать работу с доступной задачей.</p>
      </section>
    );
  return children;
}

function needsSelection(explicit: boolean, path: string, ready: boolean, known: boolean) {
  return !explicit && path === '/' && ready && !known;
}
