import { z } from 'zod';
import { zProjectSummary, zTaskSummary } from './generated/zod.gen';
import { resourceRequest } from './resource-client';

export const readProjects = () => resourceRequest('/projects', z.array(zProjectSummary));

export const readTasks = (projectId: string) =>
  resourceRequest(`/projects/${encodeURIComponent(projectId)}/tasks`, z.array(zTaskSummary));
