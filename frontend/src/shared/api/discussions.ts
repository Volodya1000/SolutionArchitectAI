import { z } from 'zod';
import { zDiscussionSubject, zCreateDiscussion, zDiscussionView } from './generated/zod.gen';
import { chatSchema } from './client';
import { legacyTaskScope, useTaskApiFactory, type TaskScope } from './task-context';
import { ApiError } from './api-error';
import { clarificationSchema } from './clarifications';

export type DiscussionSubject = z.infer<typeof zDiscussionSubject>;
export const discussionCommandSchema = zCreateDiscussion;
export type DiscussionCommand = z.input<typeof discussionCommandSchema>;
export const discussionSchema = zDiscussionView;
export type DiscussionBinding = z.infer<typeof discussionSchema>;

function createApi(scope: TaskScope) {
  const resourceRequest = scope.resource;
  const readDiscussion = (id: string) =>
    resourceRequest(`/chats/${encodeURIComponent(id)}/discussion`, discussionSchema.nullable());
  const readDiscussionClarifications = (id: string) =>
    resourceRequest(
      `/chats/${encodeURIComponent(id)}/discussion/clarifications`,
      clarificationSchema.nullable(),
    );
  const startDiscussion = (command: DiscussionCommand) =>
    resourceRequest('/discussions', chatSchema, { method: 'POST', body: JSON.stringify(command) });
  async function recoverDiscussion(id: string) {
    try {
      return await resourceRequest(`/discussion-operations/${encodeURIComponent(id)}`, chatSchema);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  }
  return { readDiscussion, readDiscussionClarifications, startDiscussion, recoverDiscussion };
}
export const { readDiscussion, readDiscussionClarifications, startDiscussion, recoverDiscussion } =
  createApi(legacyTaskScope);
export const useDiscussionApi = () => useTaskApiFactory(createApi);
