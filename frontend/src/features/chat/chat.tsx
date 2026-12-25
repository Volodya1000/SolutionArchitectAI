import { diagramSourcesOptions } from '../../shared/api/queries/diagram-queries';
import { architectureDraftOptions } from '../../shared/api/queries/workspace-queries';
import { CitationContext } from './citation-context';
import { AnswerReviewCard } from '../clarifications';
import { useLocation } from 'react-router';
import { discussionOptions } from '../../shared/api/queries/discussion-queries';
import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  useExternalStoreRuntime,
} from '@assistant-ui/react';
import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { type Message, type Snapshot } from '../../shared/api/contracts/chat-contracts';
import { diagramMessages } from '../../shared/api/resources/diagrams';
import { proposalMessages } from '../../shared/api/resources/proposals';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { Button } from '../../shared/ui/button';
import { QueryStatus } from '../../shared/ui/feedback/query-status';
import { ChatContext } from './chat-context';
import { TaskMemoryLink } from '../decision-memory';
import { DiagramPicker } from '../diagrams';
import { ProposalPicker } from '../proposals';
import { SketchPicker, useSketchIndex } from '../sketches';
import { Composer } from './composer';
import { DiscussionLifecycle } from './discussion-lifecycle';
import { AssistantMessage, UserMessage } from './messages';
import { useChat } from './use-chat';
import { ChatActionContext } from '../../shared/ui/navigation/chat-action';
import { useChatLayout } from './use-chat-layout';
import { ArrowLeft, PanelRightClose, PanelRightOpen } from 'lucide-react';

type ChatState = ReturnType<typeof useChat>;

function useDiagramIndex(snapshot: Snapshot | undefined, chatId: string) {
  const { key: scopeKey } = useTaskScope();
  const taskId = snapshot?.chat.task_id ?? '';
  return useQuery({
    queryKey: taskKeys(scopeKey).diagramMessages(taskId, chatId),
    queryFn: () => diagramMessages(taskId, chatId),
    enabled: Boolean(snapshot),
  });
}

function useProposalIndex(snapshot: Snapshot | undefined, chatId: string) {
  const { key: scopeKey } = useTaskScope();
  const taskId = snapshot?.chat.task_id ?? '';
  return useQuery({
    queryKey: taskKeys(scopeKey).proposalMessages(taskId, chatId),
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
          position: message.position,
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

function findProposal(data: Snapshot | undefined, index: string[] | undefined, hash: string) {
  const anchored = hash.startsWith('#proposal-');
  return data?.messages.findLast(
    (m) => index?.includes(m.id) && (!anchored || hash === '#proposal-' + m.id),
  )?.id;
}

function useConversationModel() {
  const scope = useTaskScope();
  const draft = useQuery({ ...architectureDraftOptions(scope.key, scope.taskId), retry: false });
  const model = draft.data?.model;
  return {
    hasModel: Boolean(model),
    withViews: model?.views.length ? draft.data?.version : undefined,
  };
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
  const scope = useTaskScope();
  const binding = useQuery(discussionOptions(scope, chatId));
  const { hasModel, withViews } = useConversationModel();
  const hash = useLocation().hash;
  const anchored = hash.startsWith('#proposal-');
  const proposalId = findProposal(data, proposalIndex.data, hash);
  const closed = data?.chat.state === 'closed';
  const layout = useChatLayout();
  return (
    <div className="conversation-layout">
      <div className="conversation-toolbar">
        <ChatPanelToggle layout={layout} />
        {data && <DiscussionLifecycle chat={data.chat} running={Boolean(state.run)} />}
        {hasModel && <TaskMemoryLink chatId={chatId} compact />}
      </div>
      <div
        className="discussion-workspace"
        data-empty={data?.messages.length === 0}
        data-panel-only={layout.panelOnly}
        data-editing={!layout.composing}
      >
        <div
          className="chat-panel"
          id="chat-panel"
          hidden={!layout.visible}
          onFocusCapture={layout.focusContext}
        >
          <ChatActionContext.Provider value={layout.controller}>
            <ChatContext chatId={chatId} proposalId={proposalId}>
              <ChatTools data={data} chatId={chatId} withViews={withViews} />
            </ChatContext>
          </ChatActionContext.Provider>
        </div>
        <div
          className="chat-column"
          hidden={layout.panelOnly}
          onFocusCapture={layout.focusMessages}
        >
          <QueryStatus
            query={diagramIndex}
            failure="Не удалось открыть сохранённые схемы."
            retryLabel="Повторить загрузку схем"
            loading="Загружаем сохранённые схемы…"
          />
          <QueryStatus
            query={proposalIndex}
            failure="Не удалось открыть сохранённые предложения."
            retryLabel="Повторить загрузку предложений"
            loading="Загружаем сохранённые предложения…"
          />
          <QueryStatus
            query={sketchIndex}
            failure="Не удалось открыть сохранённые эскизы."
            retryLabel="Повторить загрузку эскизов"
          />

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
              autoScroll={!anchored}
              scrollToBottomOnInitialize={!anchored}
              scrollToBottomOnThreadSwitch={!anchored}
              role="region"
              aria-label="История сообщений"
              tabIndex={0}
            >
              <h2 className="sr-only">История сообщений</h2>

              <CitationContext value={Boolean(binding.data)}>
                <ThreadPrimitive.Messages components={{ UserMessage, AssistantMessage }} />
              </CitationContext>
              <AnswerReviewCard
                key={chatId}
                chatId={chatId}
                lastMessage={data?.messages.at(-1)?.id}
                userText={latestUserText(data)}
                closed={closed}
                running={Boolean(state.run)}
              />
            </ThreadPrimitive.Viewport>
            <div hidden={!layout.composing}>
              {!closed && <Composer state={state} chatId={chatId} />}
            </div>
          </ThreadPrimitive.Root>
        </div>
      </div>
    </div>
  );
}

function ChatPanelToggle({ layout }: { layout: ReturnType<typeof useChatLayout> }) {
  if (!layout.composing) {
    return (
      <Button variant="outline" onClick={layout.backToMessage}>
        <ArrowLeft size={16} aria-hidden="true" />
        Вернуться к сообщению
      </Button>
    );
  }
  const Icon = layout.visible ? PanelRightClose : PanelRightOpen;
  return (
    <Button
      variant="outline"
      aria-expanded={layout.visible}
      aria-controls="chat-panel"
      onClick={layout.toggle}
    >
      <Icon size={16} aria-hidden="true" />
      {layout.visible ? 'Скрыть контекст' : 'Контекст и действия'}
    </Button>
  );
}

function latestUserText(data: Snapshot | undefined) {
  return data?.messages.findLast((message) => message.role === 'user')?.content;
}
function canUseModel(data: Snapshot | undefined, question: boolean) {
  return Boolean(data && data.chat.state !== 'closed' && !question);
}

function CurrentDiagram({ version }: { version: number | undefined }) {
  if (version === undefined) return null;
  return (
    <TaskLink to={'/model?draft=' + version + '&tab=diagram'} className="button button-outline">
      Открыть схемы черновика №{version}
    </TaskLink>
  );
}

function ChatTools({
  data,
  chatId,
  withViews,
}: {
  withViews: number | undefined;
  data: Snapshot | undefined;
  chatId: string;
}) {
  const scope = useTaskScope();
  const discussion = useQuery({
    ...discussionOptions(scope, chatId),
    enabled: Boolean(data),
    retry: false,
  });
  const available = canUseModel(data, discussion.data?.kind === 'question');
  const sources = useQuery({
    ...diagramSourcesOptions(scope.key, scope.taskId),
    enabled: available,
  });
  if (!available || !data) return null;
  if (sources.isError)
    return (
      <QueryStatus
        query={sources}
        failure="Не удалось проверить доступные редакции модели."
        retryLabel="Обновить редакции"
      />
    );
  if (!sources.data?.length) return null;
  const showDiagram = Boolean(withViews) || sources.data.some((x) => x.source.kind === 'git');
  return (
    <div className="chat-tools" role="group" aria-label="Действия с моделью">
      <CurrentDiagram version={withViews} />
      {showDiagram && (
        <DiagramPicker key={`diagram:${chatId}`} taskId={data.chat.task_id} chatId={chatId} />
      )}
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
