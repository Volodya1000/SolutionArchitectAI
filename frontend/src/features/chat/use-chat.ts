import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import {
  runSchema,
  snapshotSchema,
  terminal,
  type Snapshot,
} from '../../shared/api/contracts/chat-contracts';
import { mergeChatMetadata } from '../../shared/api/contracts/chat-metadata';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import {
  InputValidationError,
  MESSAGE_LIMIT,
  MESSAGE_LIMIT_HINT,
  messageLength,
} from '../../shared/api/errors/validation';
import { sessionStore } from '../../shared/storage/session-storage';
import { chatDraftKey, readPending, savePending } from './pending-command';
import { subscribeToRun } from './run-events';
import { reconcileHistory } from './stream';

function useOnline() {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    return () => {
      window.removeEventListener('online', update);
      window.removeEventListener('offline', update);
    };
  }, []);
  return online;
}

function useHistoryTitle(snapshot: Snapshot | undefined) {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  const chatMetadata = snapshot?.chat;
  useEffect(() => {
    if (!chatMetadata) return;
    client.setQueryData<Snapshot['chat'][]>(taskKeys(scopeKey).chats(), (current) =>
      current?.map((saved) => {
        if (saved.id !== chatMetadata.id) return saved;
        return mergeChatMetadata(saved, {
          ...saved,
          title: chatMetadata.title,
          title_state: chatMetadata.title_state,
          title_revision: chatMetadata.title_revision,
          state: chatMetadata.state,
          state_revision: chatMetadata.state_revision,
        });
      }),
    );
  }, [client, chatMetadata, scopeKey]);
}

export function useChat(chatId: string) {
  const scope = useTaskScope();
  const { key: scopeKey, request } = scope;
  const online = useOnline();
  const client = useQueryClient();
  const key = taskKeys(scopeKey).chat(chatId);
  const query = useQuery({
    queryKey: key,
    queryFn: () => request(`/chats/${chatId}`, snapshotSchema),
    structuralSharing: (current, incoming) =>
      reconcileHistory(current as Snapshot | undefined, incoming as Snapshot),
  });
  useHistoryTitle(query.data);
  const [failedRunId, setFailedRunId] = useState<string>();
  const pending = useRef(readPending(chatId, scope.taskId));
  const run = query.data?.runs.find((item) => !terminal(item));
  const awaitingTitle = query.data && ['pending', 'running'].includes(query.data.chat.title_state);
  const titleRun = awaitingTitle
    ? query.data?.runs.find((item) => item.status === 'completed')
    : undefined;
  const runId = run?.id ?? titleRun?.id;
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const send = useMutation({
    mutationFn: async (content: string) => {
      if (messageLength(content) > MESSAGE_LIMIT)
        throw new InputValidationError(MESSAGE_LIMIT_HINT);
      if (pending.current?.content !== content)
        pending.current = { command_id: crypto.randomUUID(), content };
      savePending(chatId, pending.current, scope.taskId);
      const value = await request(`/chats/${chatId}/runs`, runSchema, {
        method: 'POST',
        body: JSON.stringify(pending.current),
      });
      pending.current = null;
      savePending(chatId, null, scope.taskId);
      if (sessionStore.get(chatDraftKey(scope.taskId, chatId)) === content)
        sessionStore.remove(chatDraftKey(scope.taskId, chatId));
      return value;
    },
    onError: (error) => {
      if (error instanceof InputValidationError) {
        pending.current = null;
        savePending(chatId, null, scope.taskId);
      }
    },
    onSuccess: () => client.invalidateQueries({ queryKey: taskKeys(scopeKey).chats() }),
    onSettled: refresh,
  });
  const cancel = useMutation({
    mutationFn: () => {
      if (!run) return Promise.resolve();
      return request(`/runs/${run.id}/cancel`, runSchema, { method: 'POST' }).then(() => undefined);
    },
    onSettled: refresh,
  });
  useEffect(() => {
    if (!runId || !online) return;
    return subscribeToRun(
      client,
      chatId,
      runId,
      (failed) => setFailedRunId(failed ? runId : undefined),
      scope,
    );
  }, [chatId, runId, client, online, scope]);
  return {
    query,
    run,
    send,
    cancel,
    connectionError: Boolean(run) && (failedRunId === runId || !online),
    pending,
  };
}
