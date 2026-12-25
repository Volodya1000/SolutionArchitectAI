import type { z } from 'zod';
import {
  zAnswerEvent,
  zAssumptionDetails,
  zAnswerReview,
  zReviewActionApiChatsChatIdAnswerReviewPostBody,
} from '../generated/zod.gen';
import { useTaskApiFactory, type TaskScope } from '../scope/task-context';

export const assumptionFields = zAssumptionDetails.keyof().options;
export const reviewCommand = zReviewActionApiChatsChatIdAnswerReviewPostBody;
export type ReviewCommand = z.infer<typeof reviewCommand>;
export type ReviewEvent = z.infer<typeof zAnswerEvent>;
export type Review = z.infer<typeof zAnswerReview>;

function reviewApi(scope: TaskScope) {
  const path = (chatId: string) => '/chats/' + encodeURIComponent(chatId) + '/answer-review';
  const read = (chatId: string) => scope.resource(path(chatId), zAnswerReview);
  return {
    read,
    recover: async (chatId: string, id: string) =>
      (await read(chatId)).events.find((e) => e.operation_id === id) ?? null,
    execute: (chatId: string, command: ReviewCommand) =>
      scope.resource(path(chatId), zAnswerEvent, { method: 'POST', body: JSON.stringify(command) }),
  };
}
export const useReviewApi = () => useTaskApiFactory(reviewApi);
