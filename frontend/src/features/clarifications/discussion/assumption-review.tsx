import { Fragment, useState } from 'react';
import { z } from 'zod';
import type { ReviewCommand, ReviewEvent } from '../../../shared/api/resources/answer-review';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { savedValue } from '../commands/saved-command';

type Proposal = Extract<ReviewEvent, { kind: 'assumption' | 'verification' }>;
type Content = Extract<Proposal, { kind: 'assumption' }>['content'];
const fields = {
  text: 'Точный текст допущения',
  basis: 'Основание',
  scope: 'Условия и границы применимости',
  responsible: 'Ответственный',
  verification_condition: 'Способ или условие проверки',
  consequences: 'Последствия',
  mitigation: 'Меры снижения риска',
  open_remainder: 'Что останется открытым',
  reason: 'Причина пересмотра или отказа',
  rejectionReason: 'Причина пересмотра или отказа',
  evidence: 'Основание и доказательство проверки',
} as const;
const draftSchema = z
  .object({
    mode: z.enum(['view', 'edit', 'reject']),
    text: z.string(),
    basis: z.string(),
    scope: z.string(),
    responsible: z.string(),
    verification_condition: z.string(),
    consequences: z.string(),
    mitigation: z.string(),
    open_remainder: z.string(),
    newRemainder: z.boolean().default(false),
    reason: z.string(),
    rejectionReason: z.string().optional(),
    evidence: z.string(),
  })
  .transform((draft) => ({
    ...draft,
    rejectionReason: draft.rejectionReason ?? (draft.mode === 'reject' ? draft.reason : ''),
  }));
type Draft = z.infer<typeof draftSchema>;

export function AssumptionDetails({ proposal }: { proposal: Proposal }) {
  if (proposal.kind === 'verification')
    return (
      <div className="human-decision">
        <strong>Предложение результата проверки · редакция {proposal.version}</strong>
        <p>
          {proposal.content.resolution === 'confirm'
            ? 'Подтверждение по результатам проверки'
            : 'Опровержение принятого допущения'}
        </p>
        <p className="review-text">Доказательство · {proposal.content.evidence}</p>
        <p>Ожидаемая редакция решения · {proposal.expected_revision}</p>
      </div>
    );
  const content = proposal.content;
  return (
    <div className="human-decision">
      <strong>
        {proposal.purpose === 'accept'
          ? 'Предложение рабочего допущения'
          : 'Предложение пересмотра'}{' '}
        · редакция {proposal.version}
      </strong>
      <p className="review-text">{content.text}</p>
      <dl className="metadata-grid">
        <dt>Основание</dt>
        <dd>{content.basis}</dd>
        <dt>Область применимости</dt>
        <dd>{content.scope}</dd>
        {Object.entries(content.assumption).map(([key, value]) => (
          <Fragment key={key}>
            <dt>{fields[key as keyof typeof content.assumption]}</dt>
            <dd>{value}</dd>
          </Fragment>
        ))}
        <dt>Что останется открытым</dt>
        <dd>
          <RemainderDetails content={content} />
        </dd>
        <dt>Причина</dt>
        <dd>{proposal.reason}</dd>
      </dl>
      <p className="notice">
        Рабочее допущение подлежит проверке. Принятие не подтверждает его истинность. Утверждённые
        правила BRD изменяются отдельной операцией.
      </p>
    </div>
  );
}

export function AssumptionActions({
  chatId,
  proposal,
  selected,
  current,
  canSubmit,
  submit,
}: {
  chatId: string;
  proposal: Proposal;
  selected: boolean;
  current: boolean;
  canSubmit: boolean;
  submit: (command: ReviewCommand) => void;
}) {
  const { key } = useTaskScope();
  const store = savedValue(
    `assumption-review-draft:${chatId}:${proposal.proposal_id}`,
    draftSchema,
    key,
  );
  const initial = initialDraft(proposal);
  const [draft, setDraft] = useState(() => store.read() ?? initial);
  function update(next: Draft) {
    setDraft(next);
    store.save(next);
  }
  const target = () => ({
    operation_id: crypto.randomUUID(),
    proposal_id: proposal.proposal_id,
    expected_version: proposal.version,
  });
  const enabled = current && canSubmit;
  if (!selected && draft.mode === 'view') return null;
  if (draft.mode === 'view')
    return (
      <div className="review-actions">
        <Button disabled={!enabled} onClick={() => submit({ ...target(), action: 'apply' })}>
          {applyLabel(proposal)}
        </Button>
        <Button variant="outline" onClick={() => update({ ...draft, mode: 'edit' })}>
          Исправить
        </Button>
        <Button variant="ghost" onClick={() => update({ ...draft, mode: 'reject' })}>
          {proposal.kind === 'verification'
            ? 'Отменить предложение о проверке'
            : 'Отклонить предложение'}
        </Button>
      </div>
    );
  const names = editorFields(draft, proposal);
  return (
    <section
      className="clarification-form"
      aria-label={`Черновик предложения · редакция ${proposal.version}`}
    >
      {!current && (
        <p role="status">
          Черновик прежнего предложения. Доступен для просмотра и копирования. Применение запрещено.
        </p>
      )}
      {names.map((name) => (
        <label key={name}>
          {fields[name]}
          <textarea
            maxLength={16000}
            readOnly={!current}
            value={draft[name]}
            onChange={(e) => update({ ...draft, [name]: e.target.value })}
          />
        </label>
      ))}
      <RemainderChoice draft={draft} proposal={proposal} current={current} update={update} />
      <Button
        disabled={
          !enabled || names.some((name) => name !== 'open_remainder' && !draft[name].trim())
        }
        onClick={() => {
          if (draft.mode === 'reject')
            submit({ ...target(), action: 'reject', reason: draft.rejectionReason });
          else if (proposal.kind === 'verification')
            submit({
              ...target(),
              action: 'refine_verification',
              content: { ...proposal.content, evidence: draft.evidence },
            });
          else
            submit({
              ...target(),
              action: 'refine_assumption',
              reason: draft.reason,
              content: {
                text: draft.text,
                basis: draft.basis,
                scope: draft.scope,
                ...remainderContent(draft, proposal.content),
                assumption: {
                  responsible: draft.responsible,
                  verification_condition: draft.verification_condition,
                  consequences: draft.consequences,
                  mitigation: draft.mitigation,
                },
              },
            });
        }}
      >
        {draft.mode === 'reject' ? 'Подтвердить отказ' : 'Создать новую редакцию'}
      </Button>
      <Button variant="ghost" onClick={() => update({ ...draft, mode: 'view' })}>
        Отмена
      </Button>
      <Button
        variant="ghost"
        onClick={() => {
          store.clear();
          setDraft(initial);
        }}
      >
        Удалить черновик
      </Button>
    </section>
  );
}

function RemainderDetails({ content }: { content: Content }) {
  return (
    <>
      {content.remainder?.kind === 'retain' && (
        <p>Существующий открытый вопрос · редакция {content.remainder.expected_revision}</p>
      )}
      {content.remainder?.kind === 'new' && <p>Новый открытый вопрос</p>}
      {content.remainder?.text ??
        content.open_remainder ??
        'Остальные открытые вопросы и обязательные конфликты. Ранее сохранённый остаток сохраняется.'}
    </>
  );
}

function RemainderChoice({
  draft,
  proposal,
  current,
  update,
}: {
  draft: Draft;
  proposal: Proposal;
  current: boolean;
  update: (draft: Draft) => void;
}) {
  if (
    draft.mode !== 'edit' ||
    proposal.kind !== 'assumption' ||
    proposal.content.remainder?.kind !== 'retain'
  )
    return null;
  return (
    <label>
      <input
        type="checkbox"
        disabled={!current}
        checked={draft.newRemainder}
        onChange={(e) => update({ ...draft, newRemainder: e.target.checked })}
      />
      Создать отдельный новый вопрос; прежний остаток останется открытым
    </label>
  );
}

function initialDraft(proposal: Proposal): Draft {
  return {
    mode: 'view',
    text: '',
    basis: '',
    scope: '',
    responsible: '',
    verification_condition: '',
    consequences: '',
    mitigation: '',
    open_remainder: '',
    newRemainder: false,
    reason: '',
    rejectionReason: '',
    evidence: '',
    ...(proposal.kind === 'assumption'
      ? {
          ...proposal.content,
          ...proposal.content.assumption,
          open_remainder: proposal.content.remainder?.text ?? proposal.content.open_remainder ?? '',
          reason: proposal.reason,
        }
      : { evidence: proposal.content.evidence }),
  };
}

function remainderContent(
  draft: Draft,
  content: Content,
): Pick<Content, 'open_remainder' | 'remainder'> {
  if (!content.remainder) return { open_remainder: draft.open_remainder || null };
  if (!draft.open_remainder) return { open_remainder: null, remainder: null };
  return {
    open_remainder: null,
    remainder:
      content.remainder.kind === 'retain' && !draft.newRemainder
        ? { ...content.remainder, text: draft.open_remainder }
        : { kind: 'new', text: draft.open_remainder },
  };
}
function editorFields(draft: Draft, proposal: Proposal): (keyof typeof fields)[] {
  return draft.mode === 'reject'
    ? ['rejectionReason']
    : proposal.kind === 'verification'
      ? ['evidence']
      : [
          'text',
          'basis',
          'scope',
          'responsible',
          'verification_condition',
          'consequences',
          'mitigation',
          'open_remainder',
          'reason',
        ];
}

function applyLabel(proposal: Proposal) {
  if (proposal.kind === 'verification')
    return proposal.content.resolution === 'confirm'
      ? 'Подтвердить по результатам проверки'
      : 'Зафиксировать опровержение';
  return proposal.purpose === 'accept'
    ? 'Принять как рабочее допущение'
    : 'Подтвердить новую редакцию';
}
