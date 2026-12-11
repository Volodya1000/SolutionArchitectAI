import { useQuery } from '@tanstack/react-query';
import { SunMoon } from 'lucide-react';
import { type ReactNode } from 'react';
import { request } from '../../shared/api/transport/client';
import { modelStatusSchema } from '../../shared/api/contracts/model-status';
import { themeSchema } from '../../shared/api/contracts/preferences';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useTheme } from '../../shared/ui/theme/theme-context';
import { TaskPicker } from '../tasks/task-picker';
import { type TaskSelection } from '../tasks/task-selection';
export function ProjectHeading({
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

export function ThemeSelect() {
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

export function ModelIndicator() {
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

export function WorkspaceGate({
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
