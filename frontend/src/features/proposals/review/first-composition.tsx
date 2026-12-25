import { sourceLocation } from '../../../shared/ui/labels/resource-labels';
import { DesignComparison, RequestRevision } from './design-revision';
import { DesignPreview } from './design-preview';
import { useReviewDraft } from './use-review-draft';
import { useState } from 'react';
import type { ProposalView, StartFirstDesign } from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { ExtractionWarnings } from '../../../shared/ui/content/extraction-status-details';
import { firstDesignCommand } from '../creation/first-design-command';
import { FirstOutcome } from '../first-launch';
import { useFirstCommand } from '../hooks/use-proposal-command';

type Review = NonNullable<ProposalView['first_design']>;
type Design = Review['design'];
type Item = Design['system'];
type Selection = NonNullable<StartFirstDesign['selection']>;
type Props = {
  proposal: ProposalView;
  review: Review;
  editing: boolean;
  edit: (value: boolean) => void;
};
const origins = {
  documented_existing: 'Существует по BRD',
  proposed_new: 'Предлагается',
  unconfirmed_external: 'Требует уточнения',
};
const roles = { component: 'Компонент', external: 'Внешняя система', actor: 'Участник' };
const access = {
  read: 'Чтение',
  write: 'Запись',
  read_write: 'Чтение и запись',
  not_applicable: 'Обмен',
};

function rows(d: Design) {
  const items = [d.system, ...d.participants, ...d.datasets, ...d.calls, ...d.flows];
  const names = new Map(items.map((i) => [i.key, i.name]));
  const name = (key: string) => names.get(key) ?? 'Не определено';
  const participants = d.participants.map((p) => ({
    item: p,
    label: roles[p.kind] + ' · ' + origins[p.origin],
    detail: p.existence_quote,
    locked: p.origin === 'documented_existing',
  }));
  const data = d.datasets.map((x) => ({
    item: x,
    label: 'Данные',
    detail:
      'Владелец · ' +
      name(x.owner) +
      (x.storage ? ' · Хранение · ' + name(x.storage) : ' · Без постоянного хранения'),
    locked: false,
  }));
  const calls = d.calls.map((c) => ({
    item: c,
    label: 'Вызов · ' + name(c.caller) + ' → ' + name(c.target),
    detail: null,
    locked: false,
  }));
  const flows = d.flows.map((f) => ({
    item: f,
    label: 'Поток · ' + name(f.source) + ' → ' + name(f.target),
    detail:
      access[f.access] +
      ' · ' +
      f.data.map(name).join(', ') +
      (f.call ? ' · Вызов «' + name(f.call) + '»' : ''),
    locked: false,
  }));
  return {
    items,
    name,
    list: [
      {
        item: d.system,
        label: 'Граница системы · предлагается',
        detail: 'За границей · ' + d.exclusions,
        locked: false,
      },
      ...participants,
      ...data,
      ...flows,
      ...calls,
    ],
  };
}

function ItemSources({ item, proposal }: { item?: Item; proposal: ProposalView }) {
  const evidence = proposal.evidence.filter((e) => !item || item.refs.includes(e.ref));
  return (
    <details>
      <summary>
        {item ? 'Основания' : 'Все основания принятого анализа'} ({evidence.length})
      </summary>
      {evidence.map((e) => (
        <div className="proposal-evidence" key={e.ref}>
          <strong>
            {e.analysis_ref
              ? e.analysis_ref.unverified_assumption
                ? 'Допущение анализа'
                : 'Решение архитектора'
              : 'Требование'}
          </strong>
          <p>{e.quote}</p>
          {e.analysis_ref && (
            <p>
              {e.claim} · {e.context_text}
            </p>
          )}
          {e.sources.map((s) => (
            <p key={s.id}>
              {s.quote === e.quote ? null : s.quote}{' '}
              {s.view_url && (
                <TaskLink to={s.view_url} target="_blank" rel="noreferrer">
                  {sourceLocation(s.locator)}
                </TaskLink>
              )}
            </p>
          ))}
        </div>
      ))}
    </details>
  );
}

function Entry({
  row,
  proposal,
  editing,
  system,
  edited,
}: {
  row: ReturnType<typeof rows>['list'][number];
  proposal: ProposalView;
  editing: boolean;
  system: boolean;
  edited: boolean;
}) {
  const { item, locked } = row;
  return (
    <section className="first-item" aria-label={item.name}>
      <small>
        {row.label}
        {edited ? ' · Правка архитектора' : ''}
      </small>
      <h5>
        {editing && !system && (
          <input
            aria-label={'Включить ' + item.name}
            name="keep"
            value={item.key}
            type="checkbox"
            defaultChecked
          />
        )}{' '}
        {item.name}
      </h5>
      {editing && !locked ? (
        <>
          <label>
            Название · {item.name}
            <input name={'name-' + item.key} required maxLength={160} defaultValue={item.name} />
          </label>
          <label>
            Назначение · {item.name}
            <textarea
              name={'purpose-' + item.key}
              required
              maxLength={1800}
              defaultValue={item.purpose}
            />
          </label>
        </>
      ) : (
        <p>{item.purpose}</p>
      )}
      {row.detail && <p>{row.detail}</p>}
      <ItemSources proposal={proposal} item={item} />
    </section>
  );
}

function selection(form: FormData, proposal: ProposalView, design: Design): Selection {
  const keep = [design.system.key, ...form.getAll('keep').map(String)];
  const edits: Selection['edits'] = [];
  for (const item of rows(design).items) {
    const name = form.get('name-' + item.key);
    const purpose = form.get('purpose-' + item.key);
    if (!keep.includes(item.key) || typeof name !== 'string' || typeof purpose !== 'string')
      continue;
    if (name !== item.name || purpose !== item.purpose)
      edits.push({ key: item.key, name, purpose });
  }
  return {
    parent_id: proposal.proposal_id,
    review_digest: proposal.review_digest ?? '',
    keep,
    edits,
    consent: design.assumptions.map((_, i) => form.get('assumption-' + String(i)) === 'yes'),
  };
}

function Assumptions({ review, editing }: { review: Review; editing: boolean }) {
  const { design } = review;
  const { name } = rows(design);
  return (
    <>
      {design.assumptions.map((a, i) => (
        <section className="first-item" key={i}>
          <h5>
            {review.selection ? 'Принято для проектирования' : 'Допущение'} · {a.text}
          </h5>
          <p>Зависит от допущения · {a.depends_on.map(name).join(', ')}</p>
          <p>
            {a.responsible} · {a.verify}
          </p>
          <p>
            Риск · {a.risk} {a.mitigation}
          </p>
          {editing && (
            <label>
              Решение по допущению №{i + 1}
              <select
                name={'assumption-' + String(i)}
                required
                defaultValue={review.selection ? 'yes' : ''}
              >
                <option value="">Выберите решение</option>
                <option value="yes">Принять как допущение</option>
                <option value="no">Отклонить (снимите выбор с зависимых элементов)</option>
              </select>
            </label>
          )}
        </section>
      ))}
    </>
  );
}

function missingDependencies(design: Design, keep: string[]) {
  const { name } = rows(design);
  const required = [
    ...design.flows.map((f) => ({ key: f.key, refs: [f.source, f.target, f.call, ...f.data] })),
    ...design.calls.map((c) => ({ key: c.key, refs: [c.caller, c.target] })),
    ...design.datasets.map((d) => ({ key: d.key, refs: [d.owner, d.storage] })),
  ];
  return required
    .filter((item) => keep.includes(item.key))
    .flatMap((item) =>
      [...new Set(item.refs)].flatMap((k) =>
        k && !keep.includes(k) ? [`«${name(item.key)}» требует «${name(k)}»`] : [],
      ),
    );
}

export function FirstComposition({ proposal, review, editing, edit }: Props) {
  const { design } = review;
  const { form: formRef, key, save, cancel } = useReviewDraft(proposal, editing);
  const command = useFirstCommand(proposal.chat_id, proposal.proposal_id);
  const [missing, setMissing] = useState<string[]>([]);
  const submit = (form: FormData) => {
    if (!('digest' in proposal.requirement)) return;
    const selected = selection(form, proposal, design);
    const problems = missingDependencies(design, selected.keep);
    setMissing(problems);
    if (problems.length) return;
    command.mutation.mutate({
      ...firstDesignCommand(proposal, proposal.requirement),
      selection: selected,
    });
  };
  const blocked = command.mutation.isPending || !!command.pending;
  return (
    <div className="first-review">
      <FirstHeader {...{ proposal, review, editing, edit }} />
      {!editing && proposal.status === 'ready' && proposal.actions.includes('revise') && (
        <>
          <RequestRevision proposal={proposal} command={command} />
          <FirstOutcome command={command} />
        </>
      )}
      <form
        ref={formRef}
        key={key}
        onChange={(e) => {
          save(e);
          setMissing([]);
        }}
        onSubmit={(event) => {
          event.preventDefault();
          submit(new FormData(event.currentTarget));
        }}
      >
        <fieldset disabled={blocked}>
          <div className="first-list">
            {rows(design).list.map((row) => (
              <Entry
                key={row.item.key}
                row={row}
                proposal={proposal}
                editing={editing}
                system={row.item === design.system}
                edited={review.edited.includes(row.item.key)}
              />
            ))}
          </div>
          <h4>Ограничения</h4>
          <ItemSources proposal={proposal} />
          <ul>
            {design.constraints.map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
          <Assumptions review={review} editing={editing} />
          {editing && (
            <div className="proposal-action-buttons">
              <Button type="submit">Проверить выбранный состав</Button>
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  if (cancel()) edit(false);
                }}
              >
                Отменить правки
              </Button>
            </div>
          )}
        </fieldset>
      </form>
      {editing && missing.length > 0 && (
        <div role="alert">
          Проверьте состав
          <ul>
            {missing.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </div>
      )}
      {editing && <FirstOutcome command={command} />}
    </div>
  );
}

function comparison(proposal: ProposalView) {
  const basis = proposal.requirement;
  if (!('digest' in basis)) return null;
  const previous = basis.replaced_draft ?? basis.previous;
  if (!previous) return null;
  return {
    previous,
    baseVersion: proposal.base_version,
    acceptedVersion: proposal.accepted_version,
  };
}

function ReviewPreview({ proposal, review }: Pick<Props, 'proposal' | 'review'>) {
  const pair = comparison(proposal);
  if (proposal.status !== 'ready' && !pair?.acceptedVersion) return null;
  const { design } = review;
  return (
    <DesignPreview
      comparison={pair}
      system={design.system.name}
      participants={design.participants}
      flows={design.flows}
      datasets={design.datasets}
      connections={review.connections}
      calls={design.calls}
      name={rows(design).name}
    />
  );
}

function FirstHeader({ proposal, review, editing, edit }: Props) {
  const { design } = review;
  const links = design.calls.length + design.flows.length;
  return (
    <>
      <ExtractionWarnings warnings={proposal.coverage} />
      <DesignComparison proposal={proposal} review={review} />
      <h4>Состав проекта</h4>
      <p>
        Участники и компоненты · {design.participants.length} · Данные · {design.datasets.length} ·
        Связи · {links}
      </p>
      {!editing && <ReviewPreview proposal={proposal} review={review} />}
      {proposal.accepted_version && (
        <TaskLink
          to={
            '/model?draft=' +
            String(proposal.accepted_version) +
            '&view=' +
            proposal.view_id +
            '&snapshot=' +
            encodeURIComponent(
              JSON.stringify({
                kind: 'draft',
                version: proposal.accepted_version,
                digest: proposal.accepted_digest,
              }),
            )
          }
        >
          Открыть модель черновика №{proposal.accepted_version}
        </TaskLink>
      )}
      {proposal.status === 'ready' && proposal.actions.includes('revise') && (
        <div className="first-control">
          {editing ? (
            <p>
              Снимите выбор с ненужных элементов и всех зависимых связей. Сначала проверьте
              исправленный вариант. Черновик пока не изменится.
            </p>
          ) : (
            <>
              <Button variant="outline" onClick={() => edit(true)}>
                Изменить состав
              </Button>
              {review.design.assumptions.length > 0 && !review.selection && (
                <span>Рассмотрите допущения перед принятием.</span>
              )}
            </>
          )}
        </div>
      )}
    </>
  );
}
