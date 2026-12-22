import type { QueryClient } from '@tanstack/react-query';
import type { z } from 'zod';
import type { chatSchema } from '../../shared/api/contracts/chat-contracts';
import {
  envelopeSchema,
  terminal,
  type Run,
  type Snapshot,
} from '../../shared/api/contracts/chat-contracts';
import { applyChatMetadata, mergeChatMetadata } from '../../shared/api/contracts/chat-metadata';
import { chatTitleSchema } from '../../shared/api/contracts/chat-contracts';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { legacyTaskScope, type TaskScope } from '../../shared/api/scope/task-context';
import { mergeSnapshot } from './stream';

export function subscribeToRun(
  client: QueryClient,
  chatId: string,
  runId: string,
  connectionError: (value: boolean) => void,
  scope: TaskScope = legacyTaskScope,
): () => void {
  const scopeKey = scope.key;
  const key = taskKeys(scopeKey).chat(chatId);
  let events: EventSource;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let disposed = false;
  let answerFinished = false;
  let titleWait: ReturnType<typeof setTimeout> | undefined;

  function recover() {
    if (disposed) return;
    events.close();
    if (answerFinished) return;
    connectionError(true);
    void client.invalidateQueries({ queryKey: key }, { cancelRefetch: false });
    clearTimeout(retry);
    retry = setTimeout(connect, 1000);
  }

  function receive(event: MessageEvent<string>) {
    if (disposed) return;
    let raw: unknown;
    try {
      raw = JSON.parse(event.data);
    } catch {
      recover();
      return;
    }
    if (!receiveTitle(raw)) receiveRun(raw);
  }

  function receiveRun(raw: unknown) {
    const parsed = envelopeSchema.safeParse(raw);
    if (
      !parsed.success ||
      parsed.data.run_id !== runId ||
      parsed.data.payload.id !== runId ||
      parsed.data.payload.chat_id !== chatId ||
      parsed.data.sequence !== parsed.data.payload.sequence
    ) {
      recover();
      return;
    }
    connectionError(false);
    client.setQueryData<Snapshot>(key, (current) =>
      mergeSnapshot(current, parsed.data.payload, chatId),
    );
    if (terminal(parsed.data.payload)) finishAnswer(parsed.data.payload);
  }

  function receiveTitle(raw: unknown): boolean {
    const chatEvent = chatTitleSchema.safeParse(raw);
    if (!chatEvent.success) return false;
    const incoming = chatEvent.data.payload;
    if (
      chatEvent.data.run_id !== runId ||
      incoming.id !== chatId ||
      (scope.explicit && incoming.task_id !== scope.taskId)
    )
      return true;
    const known = client
      .getQueryData<z.infer<typeof chatSchema>[]>(taskKeys(scopeKey).chats())
      ?.find((saved) => saved.id === chatId);
    const latest = mergeChatMetadata(known, incoming);
    const chat = known
      ? {
          ...known,
          title: latest.title,
          title_state: latest.title_state,
          title_revision: latest.title_revision,
        }
      : latest;
    client.setQueryData<z.infer<typeof chatSchema>[]>(taskKeys(scopeKey).chats(), (current) =>
      current?.map((saved) => (saved.id === chat.id ? mergeChatMetadata(saved, chat) : saved)),
    );
    client.setQueryData<Snapshot>(key, (current) => applyChatMetadata(current, chat));
    if (chatEvent.data.final) {
      events.close();
      clearTimeout(titleWait);
    }
    return true;
  }

  function finishAnswer(run: Run) {
    answerFinished = true;
    const chat = client.getQueryData<Snapshot>(key)?.chat;
    if (run.status !== 'completed' || !chat || !['pending', 'running'].includes(chat.title_state))
      events.close();
    else titleWait ??= setTimeout(() => events.close(), 45000);
  }

  function connect() {
    if (disposed) return;
    events = new EventSource(scope.url(`/runs/${runId}/events`));
    events.onmessage = receive;
    events.onerror = recover;
  }

  connect();
  return () => {
    disposed = true;
    clearTimeout(retry);
    clearTimeout(titleWait);
    events.close();
  };
}
