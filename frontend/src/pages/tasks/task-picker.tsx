import { Check, ChevronDown, FolderClosed, Plus } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Button } from '../../shared/ui/button';
import { useTaskNavigate, useTaskScope } from '../../shared/api/scope/task-context';
import type { TaskSummary } from '../../shared/api/generated/types.gen';
import type { ProjectSummary } from '../../shared/api/resources/tasks';
import type { TaskSelection } from './task-selection';
import { CreateTaskForm } from './task-create';

export function TaskPicker({
  selection,
  closeMenu,
  projectName,
}: {
  selection: TaskSelection;
  projectName?: string | undefined;
  closeMenu?: (() => void) | undefined;
}) {
  const navigate = useTaskNavigate();
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [projectId, setProjectId] = useState<string>();
  const [creating, setCreating] = useState(false);
  const selectedProject =
    selection.projects.data?.find((item) => item.project_id === projectId) ??
    selection.project ??
    selection.projects.data?.[0];
  const close = useCallback(() => {
    setOpen(false);
    trigger.current?.focus();
  }, []);
  useEffect(() => {
    if (!open) return;
    (popup.current?.querySelector('button') ?? popup.current)?.focus();
    const dismiss = (event: MouseEvent) => {
      if (
        event.target instanceof Node &&
        !popup.current?.contains(event.target) &&
        !trigger.current?.contains(event.target)
      )
        setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      close();
    };
    document.addEventListener('mousedown', dismiss);
    document.addEventListener('keydown', escape, true);
    return () => {
      document.removeEventListener('mousedown', dismiss);
      document.removeEventListener('keydown', escape, true);
    };
  }, [open, close]);
  function select(taskId: string) {
    close();
    closeMenu?.();
    void navigate(`/tasks/${encodeURIComponent(taskId)}`);
  }
  return (
    <div className="task-picker">
      <button
        ref={trigger}
        type="button"
        className="project-name project-picker-trigger"
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => {
          setCreating(false);
          setOpen(!open);
        }}
      >
        <span className="sr-only">Выбрать проект и задачу: </span>
        <FolderClosed size={18} aria-hidden="true" />
        <PickerHeading selection={selection} projectName={projectName} />
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {open && (
        <div
          ref={popup}
          className="task-picker-popup"
          tabIndex={-1}
          role="dialog"
          aria-label="Проект и задача"
        >
          {creating && selectedProject ? (
            <CreateTaskForm
              projectId={selectedProject.project_id}
              select={select}
              back={() => setCreating(false)}
            />
          ) : (
            <>
              <ProjectOptions
                selection={selection}
                selected={selectedProject}
                select={setProjectId}
              />
              {selectedProject && (
                <TaskOptions
                  selection={selection}
                  project={selectedProject}
                  select={select}
                  create={() => setCreating(true)}
                />
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function PickerHeading({
  selection,
  projectName,
}: {
  selection: TaskSelection;
  projectName?: string | undefined;
}) {
  return (
    <span className="project-picker-copy">
      <small>Текущий проект</small>
      <strong>
        {selection.project?.title ??
          projectName ??
          (selection.projects.isPending ? 'Загружаем проекты…' : 'Выберите проект')}
      </strong>
      <span className="current-task-label">
        {selection.current ? `Задача · ${selection.current.title}` : 'Выбор задачи'}
      </span>
    </span>
  );
}
function ProjectOptions({
  selection,
  selected,
  select,
}: {
  selection: TaskSelection;
  selected: ProjectSummary | undefined;
  select: (id: string) => void;
}) {
  return (
    <>
      <p className="picker-label">Доступные проекты</p>
      {selection.projects.data?.map((project) => (
        <button
          type="button"
          key={project.project_id}
          className="project-option"
          aria-pressed={selected?.project_id === project.project_id}
          onClick={() => select(project.project_id)}
        >
          <span>
            <strong>{project.title}</strong>{' '}
            <small>
              {project.project_id === selection.project?.project_id
                ? 'Текущий проект'
                : 'Выбрать задачу проекта'}
            </small>
          </span>
          {selected?.project_id === project.project_id && <Check size={16} aria-hidden="true" />}
        </button>
      ))}
      {selection.projects.isPending && (
        <p role="status" className="notice">
          Загружаем проекты…
        </p>
      )}
      {selection.projects.isError && (
        <p role="alert" className="notice">
          Не удалось загрузить проекты.{' '}
          <Button variant="ghost" onClick={() => void selection.projects.refetch()}>
            Повторить
          </Button>
        </p>
      )}
      {selection.ready && selection.projects.data?.length === 0 && (
        <p className="notice">Доступных проектов пока нет.</p>
      )}
    </>
  );
}
function TaskOptions({
  selection,
  project,
  select,
  create,
}: {
  selection: TaskSelection;
  project: ProjectSummary;
  select: (id: string) => void;
  create: () => void;
}) {
  const scope = useTaskScope();
  const tasks = selection.allTasks.filter((item) => item.binding.project_id === project.project_id);
  return (
    <div className="picker-tasks">
      <p className="picker-label">Задачи проекта</p>
      {tasks.map((task) => (
        <TaskOption
          key={task.binding.task_id}
          task={task}
          active={scope.taskId === task.binding.task_id}
          select={select}
        />
      ))}
      {!selection.ready && (
        <p role="status" className="notice">
          Загружаем задачи…
        </p>
      )}
      {selection.tasks.some((query) => query.isError) && (
        <p role="alert" className="notice">
          Не удалось загрузить задачи.{' '}
          <Button
            variant="ghost"
            onClick={() => {
              for (const query of selection.tasks) void query.refetch();
            }}
          >
            Повторить
          </Button>
        </p>
      )}
      {selection.ready && tasks.length === 0 && <p className="notice">В проекте пока нет задач.</p>}
      {project.setup_error && (
        <p role="alert" className="notice">
          Хранилище проекта недоступно ({project.setup_error}). Остановите приложение и проверьте
          подключение git-data. При потере восстановите согласованную резервную копию git-data, БД и
          file-data. После исправления перезапустите приложение. Не удаляйте volumes.{' '}
          <Button variant="ghost" onClick={() => void selection.projects.refetch()}>
            Проверить состояние
          </Button>
        </p>
      )}
      {project.can_create_tasks && (
        <Button className="create-task-button" variant="outline" onClick={create}>
          <Plus size={15} aria-hidden="true" />
          Новая задача
        </Button>
      )}
    </div>
  );
}
function TaskOption({
  task,
  active,
  select,
}: {
  task: TaskSummary;
  active: boolean;
  select: (id: string) => void;
}) {
  return (
    <button
      type="button"
      className="task-option"
      aria-current={active ? 'true' : undefined}
      onClick={() => select(task.binding.task_id)}
    >
      <span>{task.title}</span>
      {active && <Check size={16} aria-hidden="true" />}
    </button>
  );
}
