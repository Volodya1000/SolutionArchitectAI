import { useContext } from 'react';
import { CitationContext } from './citation-context';
import { remarkCitationLabels } from './citation-labels';
import { ActionBarPrimitive, MessagePrimitive, useAuiState } from '@assistant-ui/react';
import { MarkdownTextPrimitive } from '@assistant-ui/react-markdown';
import { Bot, Check, Copy, UserRound } from 'lucide-react';
import { Children, isValidElement, type ComponentProps } from 'react';
import remarkGfm from 'remark-gfm';
import { Link } from 'react-router';
import { runSchema, terminal } from '../../shared/api/contracts/chat-contracts';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { DiagramCard } from '../diagrams';
import { ProposalCard } from '../proposals';
import { SketchCard } from '../sketches';
import { MessageImage } from './message-image';
import { remarkSourceRows } from './source-rows';
import { useMessageAnchor } from './use-message-anchor';

const statuses = {
  queued: 'В очереди',
  running: 'Формируется ответ…',
  waiting_input: 'Ожидает ответа архитектора',
  cancelling: 'Останавливаем генерацию…',
  cancelled: 'Генерация отменена. Частичный ответ сохранён.',
  failed: 'Ответ не завершён. Можно отправить новый запрос.',
  completed: 'Ответ завершён',
} as const;

export function UserMessage() {
  const anchor = useMessageAnchor();
  return (
    <MessagePrimitive.Root {...anchor} className="message user-message">
      <div className="avatar">
        <UserRound size={17} />
      </div>
      <div className="message-body">
        <div className="message-heading">
          <div className="message-author">Вы · Архитектор</div>
          <MessageCopy />
        </div>
        <div className="markdown">
          <MessagePrimitive.Content components={{ Text: MarkdownText, Image: ImagePart }} />
        </div>
      </div>
    </MessagePrimitive.Root>
  );
}
export function AssistantMessage() {
  const anchor = useMessageAnchor();
  const metadata = useAuiState((s) => s.message.metadata.custom);
  if (
    metadata['proposal'] === true &&
    typeof metadata['taskId'] === 'string' &&
    typeof metadata['messageId'] === 'string'
  ) {
    return (
      <MessagePrimitive.Root {...anchor} className="chat-project-card">
        <div className="chat-project-heading">Предложение архитектуры</div>
        <ProposalCard taskId={metadata['taskId']} messageId={metadata['messageId']} />
      </MessagePrimitive.Root>
    );
  }
  return (
    <MessagePrimitive.Root
      {...anchor}
      className="message assistant-message"
      role="article"
      aria-label="Ответ ассистента"
    >
      <div className="avatar bot-avatar">
        <Bot size={18} />
      </div>
      <div className="message-body">
        <div className="message-heading">
          <AssistantAuthor />
          <MessageCopy />
        </div>
        <AssistantContent />
      </div>
    </MessagePrimitive.Root>
  );
}

function MessageCopy() {
  const copied = useAuiState((state) => state.message.isCopied);
  const label = copied ? 'Исходный текст скопирован' : 'Скопировать исходный текст';
  return (
    <ActionBarPrimitive.Copy className="message-copy" aria-label={label} title={label}>
      {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
    </ActionBarPrimitive.Copy>
  );
}

function AssistantAuthor() {
  const metadata = useAuiState((s) => s.message.metadata.custom);
  const run = runSchema.safeParse(metadata['run']);
  let label = 'Модель не записана';
  if (run.success && run.data.source_check) label = 'Без вызова модели';
  else if (run.success && run.data.model.trim()) label = run.data.model;
  else if (typeof metadata['sketchId'] === 'string') label = 'Эскиз для обсуждения';
  else if (metadata['diagram'] === true) label = 'Без вызова модели';
  return (
    <div className="message-author">
      SolutionArchitectAI · <span>{label}</span>
    </div>
  );
}

function AssistantContent() {
  const metadata = useAuiState((s) => s.message.metadata.custom);
  const position = typeof metadata['position'] === 'number' ? metadata['position'] : undefined;
  if (typeof metadata['sketchId'] === 'string' && typeof metadata['taskId'] === 'string')
    return (
      <SketchCard
        taskId={metadata['taskId']}
        sketchId={metadata['sketchId']}
        position={position}
        readOnly={metadata['readOnly'] === true}
      />
    );
  if (
    metadata['diagram'] !== true ||
    typeof metadata['taskId'] !== 'string' ||
    typeof metadata['messageId'] !== 'string'
  )
    return (
      <>
        <div className="markdown">
          <MessagePrimitive.Content components={{ Text: MarkdownText, Image: ImagePart }} />
        </div>
        <MessageStatus />
      </>
    );
  return (
    <DiagramCard
      taskId={metadata['taskId']}
      messageId={metadata['messageId']}
      position={position}
    />
  );
}

function MessageStatus() {
  const metadata = useAuiState((s) => s.message.metadata.custom);
  const parsed = runSchema.safeParse(metadata['run']);
  if (!parsed.success)
    return metadata['incomplete'] ? <p role="status">Ответ не завершён.</p> : null;
  const run = parsed.data;
  return (
    <div
      className={
        run.status === 'completed' && !run.incomplete
          ? 'sr-only'
          : `run-status ${run.status === 'failed' ? 'error-text' : ''}`
      }
      role="status"
    >
      {statuses[run.status]}
      {!terminal(run) && <span className="activity-dot" />}
    </div>
  );
}

function MarkdownText() {
  const bound = useContext(CitationContext);
  const assistant = useAuiState((s) => s.message.role === 'assistant');
  const plugins =
    bound && assistant
      ? [remarkGfm, remarkSourceRows, remarkCitationLabels]
      : [remarkGfm, remarkSourceRows];
  return (
    <MarkdownTextPrimitive
      remarkPlugins={plugins}
      components={{ img: MarkdownImage, a: MarkdownLink, table: MarkdownTable }}
    />
  );
}

// A labelled scroll region needs focus so keyboard users can scroll wide tables.
/* eslint-disable jsx-a11y/no-noninteractive-tabindex */
function MarkdownTable({
  children,
  'data-source-rows': sourceRows,
}: ComponentProps<'table'> & { 'data-source-rows'?: boolean }) {
  const content = sourceRows
    ? Children.toArray(children).filter((child) => !isValidElement(child) || child.type !== 'thead')
    : children;
  return (
    <div
      className="message-table-scroll"
      role="region"
      aria-label="Таблица в сообщении"
      tabIndex={0}
    >
      <table>{content}</table>
    </div>
  );
}
/* eslint-enable jsx-a11y/no-noninteractive-tabindex */

function ImagePart({ image }: { image: string }) {
  return <MessageImage key={image} src={image} />;
}

function MarkdownImage({ src, alt }: ComponentProps<'img'>) {
  const source = typeof src === 'string' ? src : undefined;
  return <MessageImage key={source} src={source} alt={alt} />;
}

function MarkdownLink({ href, children, ...props }: ComponentProps<'a'>) {
  const scope = useTaskScope();
  if (href && /^\/requirements(?:\?|$)/u.test(href)) {
    return (
      <Link {...props} to={scope.href(href)} className="chat-requirement-link">
        {children}
      </Link>
    );
  }
  return (
    <a {...props} href={href ? scope.href(href) : href}>
      {children}
    </a>
  );
}
