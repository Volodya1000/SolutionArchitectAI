import { sourceLocation } from '../../../shared/ui/labels/resource-labels';
import { ArchitectureSources } from '../../../shared/ui/labels/architecture-sources';
import { proposalSource, type ProposalView } from '../../../shared/api/resources/proposals';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import {
  displayText,
  displayTitle,
  distinctDisplayTexts,
  markdownCells,
  parseCodedRow,
  sameDisplayText,
} from '../../../shared/ui/content/display-text';
import { OriginalText, ReadableContent } from '../../../shared/ui/content/readable-content';

function distinctRequirementTitle(
  requirement: Extract<ProposalView['requirement'], { sources: unknown }>,
): string | null {
  const cells = requirement.title.trim().startsWith('|') ? markdownCells(requirement.title) : [];
  const excerpt =
    cells.length === 2 &&
    cells[0] === requirement.code &&
    displayText(requirement.text, { omitCode: true }).startsWith(cells[1]!);
  return requirement.code && !excerpt && !sameDisplayText(requirement.title, requirement.text)
    ? displayTitle(requirement.title, 'Требование', Infinity)
    : null;
}

export function ProposalEvidence({
  requirement,
  taskId,
  version,
  compact = false,
}: {
  requirement: Extract<ProposalView['requirement'], { sources: unknown }>;
  taskId: string;
  version: number;
  compact?: boolean;
}) {
  const scope = useTaskScope();
  const title = distinctRequirementTitle(requirement);
  return (
    <section className="proposal-evidence" aria-label="Основание предложения">
      {compact ? (
        <details>
          <summary>
            Основание: {requirement.code ? `требование ${requirement.code}` : 'требование'}
          </summary>
          <RequirementContent requirement={requirement} title={title} />
          {requirement.sources
            .filter((s) => !sameDisplayText(s.quote, requirement.text))
            .map((source) => (
              <blockquote key={source.id}>
                <ReadableContent text={source.quote} />
              </blockquote>
            ))}
        </details>
      ) : (
        <>
          <h4>
            {requirement.code ? `Требование ${requirement.code}` : displayText(requirement.title)}
          </h4>
          <RequirementContent requirement={requirement} title={title} />
        </>
      )}
      {!compact &&
        requirement.sources.map((source) => (
          <div key={source.id}>
            {!sameDisplayText(source.quote, requirement.text) && (
              <blockquote>
                <ReadableContent text={source.quote} />
              </blockquote>
            )}
            <a
              href={scope.href(source.view_url ?? proposalSource(taskId, version, source.id))}
              target="_blank"
              rel="noreferrer"
              title={sourceLocation(source.locator)}
            >
              {sourceLocation(source.locator)}
            </a>
          </div>
        ))}
      {requirement.sources.length === 0 && <p>У требования нет доступных цитат.</p>}
    </section>
  );
}

function RequirementContent({
  requirement,
  title,
}: {
  requirement: Extract<ProposalView['requirement'], { sources: unknown }>;
  title: string | null;
}) {
  return (
    <>
      {title && <p>{title}</p>}
      <ReadableContent text={displayText(requirement.text, { omitCode: true })} />
      <small>Редакция требования №{requirement.revision}</small>
    </>
  );
}

const evidenceKinds: Readonly<Record<string, string>> = {
  requirement: 'Требование',
  rule: 'Правило',
  asset: 'Объект каталога',
  component: 'Компонент',
  decision: 'Решение',
  answer: 'Ответ архитектора',
  object: 'Объект каталога',
};

type Evidence = ProposalView['evidence'][number];
type EvidenceGroup = { evidence: Evidence; claims: string[]; refs: string[] };

function evidenceGroups(values: Evidence[]): EvidenceGroup[] {
  const groups = new Map<string, EvidenceGroup>();
  for (const evidence of values) {
    const identity = JSON.stringify([
      evidence.kind,
      evidence.entity_id,
      evidence.revision,
      evidence.quote,
      evidence.context_text,
      evidence.sources,
      evidence.analysis_ref,
    ]);
    const group = groups.get(identity);
    if (group) {
      group.claims = distinctDisplayTexts([...group.claims, evidence.claim]);
      if (!group.refs.includes(evidence.ref)) group.refs.push(evidence.ref);
    } else groups.set(identity, { evidence, claims: [evidence.claim], refs: [evidence.ref] });
  }
  return [...groups.values()];
}

function claimLabel(claim: string, proposal: ProposalView): string {
  if (proposal.rationale && sameDisplayText(claim, proposal.rationale))
    return 'Обоснование предложения';
  if (proposal.alternative?.split('\n').some((paragraph) => sameDisplayText(claim, paragraph)))
    return 'Альтернатива';
  return displayText(claim);
}

function evidenceContext(text: string): string {
  const lines = text.split('\n');
  return lines.every((line) => parseCodedRow(line)) ? distinctDisplayTexts(lines).join('\n') : text;
}

export function ProposalClaims({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  if (proposal.evidence.length === 0) return null;
  const groups = evidenceGroups(proposal.evidence);
  return (
    <section aria-label="Основания утверждений" className="proposal-claims">
      <details
        open={
          proposal.design_scope === 'architecture_dialogue' &&
          proposal.status === 'already_accounted'
        }
      >
        <summary>Основания утверждений ({groups.length})</summary>
        {groups.map((group, index) => {
          const factIndex = groups.findIndex(
            (entry) => entry.evidence.quote === group.evidence.quote,
          );
          return (
            <ClaimEvidence
              key={index}
              group={group}
              proposal={proposal}
              taskId={taskId}
              fact={{
                id: `proposal-${proposal.proposal_id}-evidence-fact-${factIndex}`,
                shared: factIndex !== index,
              }}
            />
          );
        })}
      </details>
    </section>
  );
}

function ClaimEvidence({
  group,
  proposal,
  taskId,
  fact,
}: {
  group: EvidenceGroup;
  proposal: ProposalView;
  taskId: string;
  fact: { id: string; shared: boolean };
}) {
  const scope = useTaskScope();
  const { evidence } = group;
  const context = evidence.context_text ? evidenceContext(evidence.context_text) : null;
  return (
    <section aria-label={displayText(group.claims[0]!)} className="proposal-evidence">
      {group.claims.map((claim, index) => (
        <h5 key={index}>{claimLabel(claim, proposal)}</h5>
      ))}
      <p>
        {evidenceKinds[evidence.kind] ?? evidence.kind} · редакция №{evidence.revision}
      </p>
      {fact.shared ? (
        <p>
          {catalogContext(evidence) ? 'Ответственность: ' : 'Та же цитата: '}
          <a href={`#${fact.id}`}>
            {parseCodedRow(evidence.quote)?.code ?? 'ранее приведённая цитата'}
          </a>
        </p>
      ) : (
        <blockquote id={fact.id} tabIndex={-1}>
          <ReadableContent text={evidence.quote} />
        </blockquote>
      )}
      <ClaimContext evidence={evidence} />
      {evidence.analysis_ref && <AnalysisEvidence reference={evidence.analysis_ref} />}
      {evidence.sources.map((source, sourceIndex) => (
        <div key={sourceIndex}>
          {!sameDisplayText(source.quote, evidence.quote) && (
            <blockquote>
              <ReadableContent text={source.quote} />
            </blockquote>
          )}
          <a
            href={scope.href(
              source.view_url ?? proposalSource(taskId, proposal.base_version, source.id),
            )}
            target="_blank"
            rel="noreferrer"
          >
            {sourceLocation(source.locator, 'Открыть цитату')}
          </a>
          {source.quote !== displayText(source.quote) && (
            <OriginalText text={source.quote} label="Исходная цитата" />
          )}
        </div>
      ))}
      <details>
        <summary>Предметная ссылка</summary>
        <p>Ссылка в контексте: {group.refs.join(', ')}</p>
        <p>{evidence.entity_id}</p>
        {evidence.context_text && evidence.context_text !== context && (
          <OriginalText text={evidence.context_text} label="Исходное основание" />
        )}
      </details>
    </section>
  );
}

const catalogKindNames: Readonly<Record<string, string>> = {
  system: 'Система',
  component: 'Компонент',
  platform: 'Платформа',
  actor: 'Участник',
  data: 'Данные',
  interface: 'Интерфейс',
};

function catalogContext(evidence: Evidence): { name: string; kind: string } | null {
  if (!['object', 'component', 'asset'].includes(evidence.kind) || !evidence.context_text)
    return null;
  const lines = evidence.context_text.split('\n');
  if (
    !lines[0]?.startsWith('name: ') ||
    !lines[1]?.startsWith('kind: ') ||
    lines[2] !== `responsibility: ${evidence.quote}`
  )
    return null;
  return { name: lines[0].slice(6), kind: lines[1].slice(6) };
}

function ClaimContext({ evidence }: { evidence: Evidence }) {
  const catalog = catalogContext(evidence);
  if (catalog)
    return (
      <>
        <p>
          Объект: <strong>{displayText(catalog.name)}</strong> ·{' '}
          {catalogKindNames[catalog.kind] ?? catalog.kind}
        </p>
        <OriginalText text={evidence.context_text} label="Исходное основание объекта" />
      </>
    );
  const context = evidence.context_text ? evidenceContext(evidence.context_text) : null;
  if (!context || sameDisplayText(context, evidence.quote)) return null;
  return (
    <>
      <h5>Полное основание</h5>
      <ReadableContent text={context} className="proposal-text" />
    </>
  );
}

type AnalysisRef = NonNullable<ProposalView['evidence'][number]['analysis_ref']>;
const analysisLabels: Record<AnalysisRef['kind'], string> = {
  question: 'Вопрос анализа',
  answer: 'Сохранённый ответ архитектора',
  risk: 'Риск анализа',
};
const analysisEntityLabels: Record<AnalysisRef['kind'], string> = {
  question: 'Вопрос',
  answer: 'Ответ',
  risk: 'Риск',
};
const analysisStatuses: Readonly<Record<string, string>> = {
  pending: 'ожидает проверки',
  confirmed: 'подтверждено',
  rejected: 'отклонено',
  open: 'открыт',
  answered: 'ответ сохранён',
};

function AnalysisEvidence({ reference }: { reference: AnalysisRef }) {
  return (
    <>
      <p>{analysisLabels[reference.kind]}</p>
      {reference.unverified_assumption && (
        <p className="notice error-text" role="alert">
          Допущение не подтверждено. Требуется проверка перед использованием как установленного
          факта.
        </p>
      )}
      <details>
        <summary>Сведения об основании анализа</summary>
        <AnalysisEvidenceDetails reference={reference} />
      </details>
    </>
  );
}

function AnalysisEvidenceDetails({ reference }: { reference: AnalysisRef }) {
  const scope = useTaskScope();
  return (
    <>
      <p>Анализ: {reference.run_id}</p>
      <p>Цикл анализа: {reference.cycle + 1}</p>
      <p>
        {analysisEntityLabels[reference.kind]}: {reference.id} · редакция №{reference.revision}
      </p>
      {reference.question_id && (
        <p>
          Вопрос: {reference.question_id} · редакция №{reference.question_revision ?? 'не указана'}
        </p>
      )}
      {reference.decision_id && <p>Решение: {reference.decision_id}</p>}
      <AnalysisAnswerMetadata reference={reference} />
      {reference.source_versions.map((source, index) => (
        <div key={`${source.version_id}:${index}`}>
          <a
            href={scope.href(
              `/documents?version=${encodeURIComponent(source.version_id)}&run=${encodeURIComponent(reference.run_id)}`,
            )}
          >
            Версия источника {index + 1}
          </a>
          <p>SHA-256: {source.sha256}</p>
        </div>
      ))}
    </>
  );
}

function AnalysisAnswerMetadata({ reference }: { reference: AnalysisRef }) {
  return (
    <>
      {reference.answer_kind && (
        <p>
          Тип ответа: {reference.answer_kind === 'assumption' ? 'допущение' : reference.answer_kind}
        </p>
      )}
      {reference.status && <p>Статус: {analysisStatuses[reference.status] ?? reference.status}</p>}
      {reference.author && <p>Автор: {reference.author}</p>}
      {reference.created_at && (
        <p>
          Сохранено:{' '}
          <time aria-label="Время сохранённого ответа" dateTime={reference.created_at}>
            {new Date(reference.created_at).toLocaleString('ru-RU')}
          </time>
        </p>
      )}
    </>
  );
}

export function ProposalSources({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  const requirement = 'sources' in proposal.requirement ? proposal.requirement.sources : [];
  const sources = [...requirement, ...proposal.evidence.flatMap((e) => e.sources)];
  const unique = new Map(
    sources.map((source) => [JSON.stringify([source.id, source.view_url]), source]),
  );
  if (!unique.size) return null;
  return (
    <ArchitectureSources
      sources={[...unique.values()].map((source) => ({
        ...source,
        view_url: source.view_url ?? proposalSource(taskId, proposal.base_version, source.id),
      }))}
    />
  );
}
