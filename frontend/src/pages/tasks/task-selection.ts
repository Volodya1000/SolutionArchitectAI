import { useQueries, useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { readProjects, readTasks } from '../../shared/api/resources/tasks';

export const projectsKey = ['workspace', 'local', 'projects'] as const;
export const projectTasksKey = (id: string) => [...projectsKey, id, 'tasks'] as const;
export function useTaskSelection() {
  const scope = useTaskScope();
  const projects = useQuery({ queryKey: projectsKey, queryFn: readProjects });
  const tasks = useQueries({
    queries: (projects.data ?? []).map((project) => ({
      queryKey: projectTasksKey(project.project_id),
      queryFn: () => readTasks(project.project_id),
    })),
  });
  const allTasks = tasks.flatMap((query) => query.data ?? []);
  const current = allTasks.find((task) => task.binding.task_id === scope.taskId);
  const project = projects.data?.find((item) => item.project_id === current?.binding.project_id);
  return {
    projects,
    tasks,
    allTasks,
    current,
    project,
    ready: projects.isSuccess && tasks.every((query) => query.isSuccess),
  };
}
export type TaskSelection = ReturnType<typeof useTaskSelection>;
