import { useState } from 'react';
import { MessageSquareDiff } from 'lucide-react';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { Button } from '../../../shared/ui/button';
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
      operation_id: crypto.randomUUID(),
      design_scope: 'initial_architecture',
      expected_version: proposal.base_version,
      expected_digest: proposal.base_digest,
      expected_base_head: proposal.base_head,
      expected_observed_head: proposal.observed_head,
      analysis_digest: basis.digest,
      confirm_evidence: true,
      selection: null,
      change: { parent_id: proposal.proposal_id, review_digest: digest, instruction: note.trim() },
      replace_existing: basis.previous?.replaces_draft ?? false,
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
  const current = basis.replaced_draft ?? prior;
  return (
    <section className="design-comparison" aria-label="Сравнение вариантов архитектуры">
      <h4>
        {current.source === 'proposal'
          ? 'Как изменилось предложение'
          : 'Сравнение с сохранённой архитектурой'}
      </h4>
      {prior.source === 'proposal' && <blockquote>{prior.instruction}</blockquote>}
      {prior.replaces_draft && proposal.status === 'ready' && (
        <p className="notice">
          Принятие заменит схему и её решения целиком. Проверьте ручные настройки, которых нет в
          новых требованиях. Прежняя модель останется в истории редакций.
        </p>
      )}
      <DifferencesWith prior={current} review={review} />
      {basis.replaced_draft && (
        <details>
          <summary>Сравнить с предыдущим предложением ИИ</summary>
          <DifferencesWith prior={prior} review={review} />
        </details>
      )}
      {proposal.parent_proposal_id && (
        <TaskLink className="text-link" to={'/proposals/' + proposal.parent_proposal_id}>
          Посмотреть предыдущий вариант
        </TaskLink>
      )}
    </section>
  );
}

function DifferencesWith({ prior, review }: { prior: ComparisonBase; review: Review }) {
  const changes = compareDesign(prior, review);
  const reasoning = compareDecisions(prior, review);
  return (
    <>
      {changes.length ? (
        <DifferenceList changes={changes} />
      ) : (
        <p>
          В показанных свойствах объектов и связей различий нет. Проверьте обоснование и
          ограничения.
        </p>
      )}
      {reasoning.length > 0 && (
        <details>
          <summary>Что изменилось в решениях и допущениях</summary>
          <DifferenceList changes={reasoning} />
        </details>
      )}
    </>
  );
}

function DifferenceList({ changes }: { changes: Differences }) {
  return (
    <div className="design-comparison-list">
      <div className="design-comparison-row">
        <strong>Было</strong>
        <strong>Предлагается</strong>
      </div>
      {changes.map(({ before, after }, i) => {
        const change = before && after ? { before, after } : null;
        return (
          <div key={i} className="design-comparison-row">
            <div className={before ? 'was' : undefined}>
              {change ? <Words change={change} previous /> : (before ?? <small>Добавлено</small>)}
            </div>
            <div className={after ? 'now' : undefined}>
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
