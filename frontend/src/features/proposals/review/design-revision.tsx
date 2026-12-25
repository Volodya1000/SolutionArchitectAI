import { useState } from 'react';
import { MessageSquareDiff } from 'lucide-react';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { PreviousProposalLink } from './previous-proposal-link';
import { Button } from '../../../shared/ui/button';
import { firstDesignCommand } from '../creation/first-design-command';
import type { useFirstCommand } from '../hooks/use-proposal-command';
import { compareDecisions, compareDesign } from './semantic-comparison';
import { Words } from '../../../shared/ui/content/word-diff';
import './design-revision.css';

type Review = NonNullable<ProposalView['first_design']>;
export function RequestRevision({
  proposal,
  command,
}: {
  proposal: ProposalView;
  command: ReturnType<typeof useFirstCommand>;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const basis = proposal.requirement;
  const digest = proposal.review_digest;
  if (!digest || !('digest' in basis)) return null;
  const submit = () => {
    if (!note.trim()) return;
    command.mutation.mutate({
      ...firstDesignCommand(proposal, basis),
      change: { parent_id: proposal.proposal_id, review_digest: digest, instruction: note.trim() },
    });
  };
  return (
    <div className="review-request">
      <Button type="button" variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
        <MessageSquareDiff aria-hidden="true" size={18} /> Попросить ИИ исправить
      </Button>
      {open && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label>
            Что нужно изменить?
            <textarea
              rows={3}
              required
              maxLength={1800}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Например, уточните назначение сервиса и дайте ему более точное имя. Остальные связи сохраните."
            />
          </label>
          <p>
            Откроется отдельный вариант для сравнения. Текущая модель сохранится до вашего
            подтверждения.
          </p>
          <Button
            type="submit"
            disabled={!note.trim() || command.mutation.isPending || Boolean(command.pending)}
          >
            Получить исправленный вариант
          </Button>
        </form>
      )}
    </div>
  );
}

type ComparisonBase = Parameters<typeof compareDesign>[0];
type Differences = ReturnType<typeof compareDesign>;

export function DesignComparison({ proposal, review }: { proposal: ProposalView; review: Review }) {
  const basis = proposal.requirement;
  if (!('previous' in basis) || !basis.previous) return null;
  const prior = basis.previous;
  const after = proposal.accepted_version ? 'Стало' : 'Предлагается';
  const current = basis.replaced_draft ?? prior;
  return (
    <section className="design-comparison" aria-label="Сравнение вариантов архитектуры">
      <h4>
        {current.source === 'proposal'
          ? 'Как изменилось предложение'
          : 'Сравнение с сохранённой архитектурой'}
      </h4>
      {prior.source === 'proposal' && <blockquote>{prior.instruction}</blockquote>}
      <DifferencesWith after={after} prior={current} review={review} />
      {basis.replaced_draft && (
        <details>
          <summary>Сравнить с предыдущим предложением ИИ</summary>
          <DifferencesWith after={after} prior={prior} review={review} />
        </details>
      )}
      {proposal.parent_proposal_id && (
        <PreviousProposalLink source={proposal.proposal_id} parent={proposal.parent_proposal_id} />
      )}
    </section>
  );
}

function DifferencesWith({
  prior,
  review,
  after,
}: {
  prior: ComparisonBase;
  review: Review;
  after: string;
}) {
  const changes = compareDesign(prior, review);
  const reasoning = compareDecisions(prior, review);
  return (
    <>
      {changes.length ? (
        <DifferenceList heading={after} changes={changes} />
      ) : (
        <p>
          В показанных свойствах объектов и связей различий нет. Проверьте обоснование и
          ограничения.
        </p>
      )}
      {reasoning.length > 0 && (
        <details>
          <summary>Что изменилось в решениях и допущениях</summary>
          <DifferenceList heading={after} changes={reasoning} />
        </details>
      )}
    </>
  );
}

function DifferenceList({ changes, heading }: { changes: Differences; heading: string }) {
  return (
    <div className="design-comparison-list">
      <div className="design-comparison-row">
        <strong>Было</strong>
        <strong>{heading}</strong>
      </div>
      {changes.map(({ before, after }, i) => {
        const change = before && after ? { before, after } : null;
        return (
          <div key={i} className="design-comparison-row">
            <div className={before ? 'was' : undefined}>
              {change ? <Words change={change} previous /> : (before ?? <small>Добавлено</small>)}
            </div>
            <div className={after ? 'now' : undefined} data-heading={heading}>
              {change ? (
                <Words change={change} previous={false} />
              ) : (
                (after ?? <small>Удалено</small>)
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
