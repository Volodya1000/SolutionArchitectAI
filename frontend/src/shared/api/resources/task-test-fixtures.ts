import { http, HttpResponse } from 'msw';
import { defaultTaskId } from '../scope/task-address';
import { fixtureId } from './test-network-fixtures';
import type { ProjectSummary } from './tasks';
import type { TaskSummary } from '../generated/types.gen';

export function defaultTaskHandlers() {
  const project: ProjectSummary = {
    project_id: fixtureId('project'),
    workspace_id: fixtureId('workspace'),
    title: 'Проект',
    can_create_tasks: true,
  };
  const task: TaskSummary = {
    title: 'Задача',
    binding: {
      task_id: defaultTaskId,
      project_id: project.project_id,
      workspace_id: project.workspace_id,
      repository_id: fixtureId('repository'),
      branch_ref: 'refs/heads/task/' + defaultTaskId,
      base_main_sha: null,
      head_sha: null,
      git_state: 'ready',
    },
  };
  return [
    http.get('/api/projects', () => HttpResponse.json([project])),
    http.get('/api/projects/' + project.project_id + '/tasks', () => HttpResponse.json([task])),
  ];
}
