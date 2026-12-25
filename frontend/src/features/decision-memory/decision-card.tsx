import { FileText, MessageSquare } from 'lucide-react';
import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { DiscussButton } from '../clarifications';
import { memoryReturnQuery } from './memory-address';
import { decisionDisplay, type DecisionDisplay, type MemorySource } from './decision-display';
import { OriginalDecision } from './original-decision';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { DecisionMeta } from './status';
import { DecisionSources } from './decision-sources';
import type { DecisionBasis } from './use-decision-basis';
import type { ReactNode } from 'react';
import { sourceName, sourceLocation } from './source-label';
import { VersionedSourceLabel } from './versioned-source-label';

type CardProps = { entry: MemoryEntry; version: number; chatId: string | undefined };

export function DecisionCard({
  entry,
  version,
  chatId,
  basis,
}: CardProps & { basis?: DecisionBasis }) {
  const display = decisionDisplay(entry);
  const origin = entry.origin;
  const query = memoryReturnQuery(entry.decision.id, version, chatId);
  return (
    <article className="memory-panel decision-card" aria-labelledby="decision-title">
      <header className="decision-heading">
        <h2 id="decision-title">{display.title}</h2>
        <DecisionMeta entry={entry} />
      </header>
      {basis && <DecisionSources entry={entry} basis={basis} />}
      <DecisionNotice entry={entry} />
      <div className="decision-narrative" role="region" aria-label="Основание выбора">
        {display.reason && (
          <Narrative
            title={entry.rationale === entry.decision.proposal ? 'Решение' : 'Почему так'}
            text={display.reason}
          />
        )}
        <DecisionGrounds display={display} entry={entry} version={version} chatId={chatId} />
        {display.alternative && (
          <Narrative title="Рассмотренная альтернатива" text={display.alternative} />
        )}
        <SourceNotes display={display} entry={entry} version={version} chatId={chatId} />
      </div>
      <footer className="decision-footer">
        <div className="memory-actions">
          <SourceActions
            sources={display.sources.length === 1 ? display.sources : []}
            decisionId={entry.decision.id}
            version={version}
            chatId={chatId}
          />
          {display.sources.length === 0 && (
            <span className="memory-muted">Источники не связаны с этой записью.</span>
          )}
          {origin && (
            <TaskLink
              to={`/chats/${origin.chat_id}?${query.toString()}#message-${origin.message_id}`}
            >
              <MessageSquare size={16} aria-hidden="true" />
              Исходное обсуждение
            </TaskLink>
          )}
          <DiscussButton subject={{ kind: 'decision', decision_id: entry.decision.id, version }} />
        </div>
        <OriginalDecision entry={entry} />
      </footer>
    </article>
  );
}

function DecisionNotice({ entry }: { entry: MemoryEntry }) {
  if (entry.decision.status === 'proposed')
    return <p className="memory-warning">Гипотеза ещё не принята архитектором.</p>;
  if (!entry.origin)
    return (
      <p className="memory-legacy">
        Исходное сообщение не связано с этой записью.{' '}
        <TaskLink to="/chats?state=closed">История обсуждений</TaskLink>
      </p>
    );
  return null;
}

function Narrative({ title, text }: { title: string; text: string }) {
  return (
    <section className="decision-section">
      <h3>{title}</h3>
      <ReadableContent text={text} showCode={false} />
    </section>
  );
}

function DecisionGrounds({ display, ...props }: { display: DecisionDisplay } & CardProps) {
  return (
    <>
      {display.requirements.map((requirement) => (
        <section
          key={requirement.id}
          className="decision-section decision-requirement"
          aria-label={requirement.label}
        >
          <h3>{requirement.label}</h3>
          {requirement.text && <ReadableContent text={requirement.text} showCode={false} />}
          {requirement.original && (
            <blockquote className="decision-original-wording">
              <span>В исходном тексте</span>
              <ReadableContent text={requirement.original} showCode={false} />
            </blockquote>
          )}
          <GroundSources ids={requirement.sourceIds} display={display} {...props} />
        </section>
      ))}
      {display.rules.map((rule) => (
        <section key={rule.id} className="decision-section" aria-label={rule.label}>
          <h3>{rule.label}</h3>
          {rule.summary && <strong className="decision-rule-summary">{rule.summary}</strong>}
          {rule.text && <ReadableContent text={rule.text} showCode={false} />}
          <GroundSources ids={rule.sourceIds} display={display} {...props} />
        </section>
      ))}
    </>
  );
}

function GroundSources({
  ids,
  display,
  entry,
  version,
  chatId,
}: { ids: string[]; display: DecisionDisplay } & CardProps) {
  if (display.sources.length < 2) return null;
  return (
    <div className="decision-ground-sources">
      <SourceActions
        sources={display.sources.filter(({ source }) => ids.includes(source.id))}
        decisionId={entry.decision.id}
        version={version}
        chatId={chatId}
        named
      />
    </div>
  );
}

function SourceNotes({
  display,
  entry,
  version,
  chatId,
}: { display: DecisionDisplay } & CardProps) {
  const bound = [...display.requirements, ...display.rules].flatMap((item) => item.sourceIds);
  return display.sources.map(({ source, text }, index) => (
    <div className="decision-source-note" key={source.id}>
      {text && (
        <section className="decision-section">
          <h3>Из источника</h3>
          <blockquote>
            <ReadableContent text={text} showCode={false} />
          </blockquote>
        </section>
      )}
      {source.evidence_status === 'unverified' && (
        <p className="memory-warning">Цитата не подтверждена исходным текстом.</p>
      )}
      {display.sources.length > 1 && !bound.includes(source.id) && (
        <SourceAction
          source={source}
          decisionId={entry.decision.id}
          version={version}
          chatId={chatId}
          compact
          label={<SourceLinkLabel source={source} sources={display.sources} position={index} />}
        />
      )}
    </div>
  ));
}

function SourceActions({
  sources,
  named = false,
  ...props
}: {
  sources: DecisionDisplay['sources'];
  named?: boolean;
  decisionId: string;
  version: number;
  chatId: string | undefined;
}) {
  return sources.map(({ source }, index) => (
    <SourceAction
      key={source.id}
      source={source}
      {...props}
      compact={named}
      label={
        named ? (
          <SourceLinkLabel source={source} sources={sources} position={index} />
        ) : (
          'Открыть источник'
        )
      }
    />
  ));
}

function SourceLinkLabel({
  source,
  sources,
  position,
}: {
  source: MemorySource;
  sources: DecisionDisplay['sources'];
  position: number;
}) {
  const versions = sources.some(
    (item) =>
      item.source.version_id !== source.version_id &&
      sourceName(item.source) === sourceName(source) &&
      sourceLocation(item.source) === sourceLocation(source),
  );
  return versions ? (
    <VersionedSourceLabel source={source} position={position} />
  ) : (
    <>
      {sourceName(source)} · {sourceLocation(source)}
    </>
  );
}

function SourceAction({
  source,
  decisionId,
  version,
  chatId,
  label,
  compact = false,
}: {
  source: MemorySource;
  decisionId: string;
  version: number;
  chatId: string | undefined;
  label: ReactNode;
  compact?: boolean;
}) {
  const scope = useTaskScope();
  const query = memoryReturnQuery(decisionId, version, chatId);
  query.set('version', source.version_id);
  if (source.fragment_id) query.set('fragment', source.fragment_id);
  if (source.fragment_id)
    return (
      <TaskLink
        className={compact ? 'memory-source-link' : 'button button-outline'}
        to={`/documents?${query.toString()}`}
      >
        <FileText size={16} aria-hidden="true" />
        {label}
      </TaskLink>
    );
  return (
    <a
      className="button button-outline"
      href={scope.url(
        `/architecture-draft/revisions/${String(version)}/sources/${source.id}/content`,
      )}
    >
      <FileText size={16} aria-hidden="true" />
      {compact ? <>Скачать: {label}</> : 'Скачать источник'}
    </a>
  );
}
