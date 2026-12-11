import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  useExternalStoreRuntime,
} from '@assistant-ui/react';
import { Sparkles } from 'lucide-react';
import { useMemo } from 'react';
import { type Message, type Snapshot } from '../../shared/api/client';
import { Button } from '../../shared/ui/button';
import { AssistantMessage, UserMessage } from './messages';
import { Composer } from './composer';
import { useChat } from './use-chat';
import { DiscussionHeader } from '../clarifications';
import { useQuery } from '@tanstack/react-query';
import { diagramMessages } from '../../shared/api/diagrams';
import { useTaskScope } from '../../shared/api/task-context';
import { DiagramPicker } from './diagram-picker';
import { proposalMessages } from '../../shared/api/proposals';
import { ProposalPicker } from './proposal-picker';
import { DiscussionLifecycle } from './discussion-lifecycle';
import { TaskMemoryLink } from '../decision-memory';
import { useDiscussionApi } from '../../shared/api/discussions';
import { SketchPicker } from './sketch-picker';
import { useSketchIndex } from './use-sketch-command';

type ChatState = ReturnType<typeof useChat>;

function useDiagramIndex(snapshot: Snapshot | undefined, chatId: string) {
  const { key: scopeKey } = useTaskScope();
  const taskId = snapshot?.chat.task_id ?? '';
  return useQuery({
    queryKey: [...scopeKey, 'diagram-messages', taskId, chatId],
    queryFn: () => diagramMessages(taskId, chatId),
    enabled: Boolean(snapshot),
  });
}

function useProposalIndex(snapshot: Snapshot | undefined, chatId: string) {
  const { key: scopeKey } = useTaskScope();
  const taskId = snapshot?.chat.task_id ?? '';
  return useQuery({
    queryKey: [...scopeKey, 'proposal-messages', taskId, chatId],
    queryFn: () => proposalMessages(taskId, chatId),
    enabled: Boolean(snapshot),
  });
}

export function Chat({ chatId }: { chatId: string }) {
  const state = useChat(chatId);
  const taskId = state.query.data?.chat.task_id ?? '';
  const diagramIndex = useDiagramIndex(state.query.data, chatId);
  const proposalIndex = useProposalIndex(state.query.data, chatId);
  const sketchIndex = useSketchIndex(taskId, chatId, Boolean(state.query.data));
  const sketchesByMessage = new Map(
    sketchIndex.data?.map((sketch) => [sketch.message_id, sketch.sketch_id]),
  );
  const runsByMessage = useMemo(
    () => new Map(state.query.data?.runs.map((run) => [run.assistant_message_id, run])),
    [state.query.data?.runs],
  );
  const runtime = useExternalStoreRuntime<Message>({
    messages: state.query.data?.messages ?? [],
    isRunning: Boolean(state.run),
    convertMessage: (message) => ({
      id: message.id,
      role: message.role,
      content: [{ type: 'text', text: message.content }],
      metadata: {
        custom: {
          incomplete: message.incomplete,
          run: runsByMessage.get(message.id),
          diagram: diagramIndex.data?.includes(message.id) ?? false,
          proposal: proposalIndex.data?.includes(message.id) ?? false,
          sketchId: sketchesByMessage.get(message.id),
          readOnly: state.query.data?.chat.state === 'closed',
          taskId,
          messageId: message.id,
        },
      },
    }),
    onNew: async (message) => {
      const text = message.content
        .filter((part) => part.type === 'text')
        .map((part) => part.text)
        .join('\n');
      await state.send.mutateAsync(text);
    },
    onCancel: () => state.cancel.mutateAsync(),
  });
  if (state.query.isPending)
    return (
      <div className="center-state" role="status">
        Загружаем историю…
      </div>
    );
  if (state.query.isError && !state.query.data)
    return (
      <div className="center-state" role="alert">
        <p>История недоступна. Проверьте подключение.</p>
        <Button
          onClick={() => {
            void state.query.refetch();
          }}
        >
          Повторить
        </Button>
      </div>
    );
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <Conversation
        state={state}
        chatId={chatId}
        diagramIndex={diagramIndex}
        proposalIndex={proposalIndex}
        sketchIndex={sketchIndex}
      />
    </AssistantRuntimeProvider>
  );
}

function Welcome() {
  return (
    <div className="welcome">
      <div className="welcome-icon">
        <Sparkles size={26} />
      </div>
      <span className="eyebrow">ОТ ТРЕБОВАНИЙ К РЕШЕНИЯМ</span>
      <h2>Обсудим вашу архитектуру</h2>
      <p>
        Опишите задачу, исследуйте варианты и уточните границы системы. История этого диалога
        сохранится.
      </p>
      <div className="suggestions">
        <span>Границы компонентов</span>
        <span>Потоки данных</span>
        <span>Компромиссы решений</span>
      </div>
    </div>
  );
}

function Conversation({
  state,
  chatId,
  diagramIndex,
  proposalIndex,
  sketchIndex,
}: {
  state: ChatState;
  chatId: string;
  diagramIndex: ReturnType<typeof useDiagramIndex>;
  proposalIndex: ReturnType<typeof useProposalIndex>;
  sketchIndex: ReturnType<typeof useSketchIndex>;
}) {
  const data = state.query.data;
  const closed = data?.chat.state === 'closed';
  return (
    <div className="discussion-workspace" data-empty={data?.messages.length === 0}>
      <DiscussionHeader chatId={chatId} />
      <div className="chat-column">
        <div className="conversation-toolbar">
          {data && <DiscussionLifecycle chat={data.chat} running={Boolean(state.run)} />}
          <TaskMemoryLink chatId={chatId} compact />
        </div>
        <DiagramHistoryStatus query={diagramIndex} />
        <ProposalHistoryStatus query={proposalIndex} />
        <SketchHistoryStatus query={sketchIndex} />
        <ChatTools data={data} chatId={chatId} />
        <ThreadPrimitive.Root className="thread">
          {state.query.isError && (
            <div className="notice error-text" role="alert">
              Не удалось обновить историю. Показана последняя загруженная переписка.
              <Button
                variant="ghost"
                onClick={() => {
                  void state.query.refetch();
                }}
              >
                Повторить
              </Button>
            </div>
          )}
          <ThreadPrimitive.Viewport
            className="thread-viewport"
            role="region"
            aria-label="История сообщений"
            tabIndex={0}
          >
            <h2 className="sr-only">История сообщений</h2>
            {data?.messages.length === 0 && <Welcome />}
            <ThreadPrimitive.Messages components={{ UserMessage, AssistantMessage }} />
          </ThreadPrimitive.Viewport>
          {!closed && <Composer state={state} chatId={chatId} />}
        </ThreadPrimitive.Root>
      </div>
    </div>
  );
}

function ChatTools({ data, chatId }: { data: Snapshot | undefined; chatId: string }) {
  const { key } = useTaskScope();
  const { readDiscussion } = useDiscussionApi();
  const discussion = useQuery({
    queryKey: [...key, 'discussion', chatId],
    queryFn: () => readDiscussion(chatId),
    enabled: Boolean(data),
    retry: false,
  });
  if (!data || data.chat.state === 'closed') return null;
  return (
    <div className="chat-tools" role="group" aria-label="Действия с моделью">
      <DiagramPicker key={`diagram:${chatId}`} taskId={data.chat.task_id} chatId={chatId} />
      <ProposalPicker
        key={`proposal:${chatId}`}
        taskId={data.chat.task_id}
        chatId={chatId}
        discussion={discussion.data}
        disabled={!discussion.isSuccess}
      />
      <SketchPicker key={`sketch:${chatId}`} taskId={data.chat.task_id} chatId={chatId} />
    </div>
  );
}

function SketchHistoryStatus({ query }: { query: ReturnType<typeof useSketchIndex> }) {
  if (!query.isError) return null;
  return (
    <div role="alert" className="notice">
      Не удалось открыть сохранённые эскизы.{' '}
      <Button
        variant="ghost"
        onClick={() => {
          void query.refetch();
        }}
      >
        Повторить загрузку эскизов
      </Button>
    </div>
  );
}

function ProposalHistoryStatus({ query }: { query: ReturnType<typeof useProposalIndex> }) {
  if (query.isError)
    return (
      <div role="alert" className="notice">
        Не удалось открыть сохранённые предложения.{' '}
        <Button
          variant="ghost"
          onClick={() => {
            void query.refetch();
          }}
        >
          Повторить загрузку предложений
        </Button>
      </div>
    );
  if (query.fetchStatus === 'fetching')
    return <p role="status">Загружаем сохранённые предложения…</p>;
  return null;
}

function DiagramHistoryStatus({ query }: { query: ReturnType<typeof useDiagramIndex> }) {
  if (query.isError)
    return (
      <div role="alert" className="notice">
        Не удалось открыть сохранённые схемы.{' '}
        <Button
          variant="ghost"
          onClick={() => {
            void query.refetch();
          }}
        >
          Повторить загрузку схем
        </Button>
      </div>
    );
  if (query.fetchStatus === 'fetching') return <p role="status">Загружаем сохранённые схемы…</p>;
  return null;
}
