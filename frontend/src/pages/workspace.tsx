import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Menu, PanelLeftClose, PanelLeftOpen, SunMoon } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router';
import { z } from 'zod';
import {
  chatSchema,
  modelStatusSchema,
  request,
  scopeKey,
  themeSchema,
} from '../shared/api/client';
import { reconcileChats } from '../shared/api/chat-metadata';
import { useTheme } from '../shared/ui/theme-context';
import { WorkspaceContent, WorkspaceHeading, type WorkspaceSection } from './workspace-content';
import { MobileNavigation, WorkspaceNavigation } from './workspace-navigation';
import { useMobileNavigation } from './workspace-navigation-state';
import { useWorkspaceContext } from './workspace-overview-cache';

export function Workspace() {
  const { chatId } = useParams();
  const location = useLocation();
  const section = workspaceSection(location.pathname);
  const navigate = useNavigate();
  const client = useQueryClient();
  const mobile = useMobileNavigation();
  const [collapsed, setCollapsed] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const { projectName, runId } = useWorkspaceContext();
  const chats = useQuery({
    queryKey: [...scopeKey, 'chats'],
    enabled: section === 'chat',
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
    mutationFn: () => request('/chats', chatSchema, { method: 'POST', body: JSON.stringify({}) }),
    onSuccess: async (chat) => {
      await client.invalidateQueries({ queryKey: [...scopeKey, 'chats'] });
      await navigate(`/chats/${chat.id}`);
    },
  });
  useEffect(() => {
    if (section === 'chat' && !chatId) {
      void client.refetchQueries({ queryKey: [...scopeKey, 'chats'] }, { cancelRefetch: false });
    }
  }, [client, section, chatId]);
  const selected = chats.data?.find((chat) => chat.id === chatId);
  return (
    <div className={`workspace${collapsed ? ' sidebar-collapsed' : ''}`}>
      <a className="skip-link" href="#conversation">
        К основному содержимому
      </a>
      {!mobile && (
        <aside id="workspace-sidebar" className="sidebar" hidden={collapsed}>
          <WorkspaceNavigation section={section} projectName={projectName} runId={runId} />
        </aside>
      )}
      {mobile && menuOpen && (
        <MobileNavigation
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
          <div className="workspace-heading">
            <span className="breadcrumb">{projectName}</span>
            <WorkspaceHeading section={section} title={selected?.title} />
          </div>
          <div className="topbar-actions">
            <ModelIndicator />
            <ThemeSelect />
          </div>
        </header>
        <WorkspaceContent
          section={section}
          chatId={chatId}
          chats={chats}
          pending={create.isPending}
          create={() => create.mutate()}
          error={create.error}
        />
      </main>
    </div>
  );
}

function workspaceSection(path: string): WorkspaceSection {
  if (path === '/documents') return 'documents';
  if (path === '/requirements') return 'requirements';
  if (path === '/') return 'overview';
  return 'chat';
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
