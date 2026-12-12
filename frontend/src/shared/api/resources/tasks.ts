import { z } from 'zod';
import { zProjectSummary, zTaskSummary, zTaskBinding } from '../generated/zod.gen';
import { resourceRequest } from '../transport/resource-client';

export const readProjects = () => resourceRequest('/projects', z.array(zProjectSummary));

export const readTasks = (projectId: string) =>
  resourceRequest(`/projects/${encodeURIComponent(projectId)}/tasks`, z.array(zTaskSummary));

export const readTaskBinding = (taskId: string) =>
  resourceRequest(`/tasks/${encodeURIComponent(taskId)}`, zTaskBinding);
export const createTask = (projectId: string, command: { operation_id: string; title: string }) =>
  resourceRequest(`/projects/${encodeURIComponent(projectId)}/tasks`, zTaskBinding, {
    method: 'POST',
    body: JSON.stringify(command),
  });

export type ProjectSummary = z.infer<typeof zProjectSummary>;
