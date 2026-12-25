import { FilePlus2, X } from 'lucide-react';
import { useRef, useState } from 'react';
import { useTaskNavigate } from '../../shared/api/scope/task-context';
import { CreateTaskForm } from './task-create';
import type { TaskSelection } from './task-selection';

function nextTitle(tasks: TaskSelection['allTasks'], projectId: string) {
  const names = new Set(
    tasks.filter((task) => task.binding.project_id === projectId).map((task) => task.title),
  );
  const base = 'Новая архитектура';
  if (!names.has(base)) return base;
  let index = 2;
  while (names.has(base + ' ' + index)) index += 1;
  return base + ' ' + index;
}

export function FreshTask({ selection, enabled }: { selection: TaskSelection; enabled: boolean }) {
  const navigate = useTaskNavigate();
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [editing, setEditing] = useState(false);
  const { project, allTasks } = selection;
  if (!enabled || !project?.can_create_tasks) return null;
  function close() {
    dialog.current?.close?.();
    setEditing(false);
    trigger.current?.focus();
  }
  return (
    <>
      <button
        type="button"
        className="shell-icon-button fresh-task"
        ref={trigger}
        title="Создать пустую задачу и сохранить предыдущую"
        aria-label="С чистого листа"
        aria-haspopup="dialog"
        onClick={() => {
          dialog.current?.showModal?.();
          setEditing(true);
        }}
      >
        <FilePlus2 size={17} aria-hidden="true" />
        <span>С чистого листа</span>
      </button>
      <dialog
        ref={dialog}
        open={editing}
        className="fresh-task-dialog"
        aria-labelledby="fresh-task-title"
        aria-describedby="fresh-task-note"
        onCancel={close}
        onKeyDown={(event) => {
          if (event.key === 'Escape') {
            event.preventDefault();
            close();
          }
        }}
      >
        <header>
          <h2 id="fresh-task-title">Начать с чистого листа</h2>
          <button
            type="button"
            className="shell-icon-button"
            aria-label="Закрыть окно"
            onClick={close}
          >
            <X aria-hidden="true" size={18} />
          </button>
        </header>
        <p id="fresh-task-note">
          В проекте «{project.title}» откроется пустая задача для нового BRD. Все документы,
          обсуждения и схемы прежней задачи останутся в меню проекта.
        </p>
        {editing && (
          <CreateTaskForm
            projectId={project.project_id}
            initialTitle={nextTitle(allTasks, project.project_id)}
            select={(id) => {
              close();
              void navigate('/tasks/' + encodeURIComponent(id) + '/documents');
            }}
          />
        )}
      </dialog>
    </>
  );
}
