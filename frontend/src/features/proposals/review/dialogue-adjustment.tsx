import { useReviewDraft } from './use-review-draft';
import { useState } from 'react';
import {
  proposalError,
  type ProposalView,
  type StartDialogue,
} from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';
import { useDialogueCommand } from '../hooks/use-proposal-command';

type Plan = NonNullable<ProposalView['dialogue_plan']>;
type Line = Plan['items'][number];
type Adjustment = NonNullable<StartDialogue['adjustment']>;
const kinds = { participant: 'Участник', dataset: 'Данные', call: 'Вызов', flow: 'Поток' };

function field(form: FormData, name: string) {
  const value = form.get(name);
  return typeof value === 'string' ? value : '';
}

function entry(form: FormData, item: Line): Adjustment['edits'] {
  const key = item.key;
  if (!form.has('keep-' + key)) return [];
  return [
    {
      key,
      purpose: field(form, 'purpose-' + key),
      refs: form.getAll('refs-' + key).map(String),
      message: field(form, 'message-' + key).trim() || null,
      extra_data: form.getAll('data-' + key).map(String),
      transient: form.has('transient-' + key),
    },
  ];
}

function lines(form: FormData, name: string) {
  return field(form, name)
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
}

function adjustment(form: FormData, plan: Plan, review: string): Adjustment {
  return {
    review_digest: review,
    edits: plan.items.flatMap((i) => entry(form, i)),
    rationale: field(form, 'rationale'),
    alternative: field(form, 'alternative'),
    consequences: field(form, 'consequences'),
    unknowns: lines(form, 'unknowns'),
    assumptions: lines(form, 'assumptions'),
  };
}

function LineEditor({ item, plan, saved }: { item: Line; plan: Plan; saved: unknown }) {
  const [active, toggle] = useState(typeof saved === 'boolean' ? saved : item.included);
  return (
    <section className="first-item">
      <label className="proposal-confirm">
        <input
          type="checkbox"
          name={'keep-' + item.key}
          value="include"
          checked={active}
          onChange={(event) => toggle(event.target.checked)}
        />
        {kinds[item.kind]} · {item.name}
      </label>
      <fieldset disabled={!active} hidden={!active}>
        <label>
          Назначение · {item.name}
          <textarea
            required
            maxLength={1800}
            rows={3}
            name={'purpose-' + item.key}
            defaultValue={item.purpose}
          />
        </label>
        {item.kind === 'dataset' && (
          <label className="proposal-confirm">
            <input name={'transient-' + item.key} type="checkbox" defaultChecked={item.transient} />
            Без сохранения · {item.name}
          </label>
        )}
        {item.kind === 'flow' && <Payload item={item} plan={plan} />}
        <details>
          <summary>Связанные основания · {item.name}</summary>
          {plan.grounds.map((g) => (
            <label className="proposal-confirm" key={g.key}>
              <input
                type="checkbox"
                name={'refs-' + item.key}
                value={g.key}
                defaultChecked={item.refs.includes(g.key)}
              />
              {g.label}
            </label>
          ))}
        </details>
      </fieldset>
    </section>
  );
}

function Payload({ item, plan }: { item: Line; plan: Plan }) {
  return (
    <details>
      <summary>Передаваемые данные · {item.name}</summary>
      <p>
        Сейчас передаются{' '}
        {plan.datasets
          .filter((d) => item.data.includes(d.key))
          .map((d) => d.label)
          .join(', ')}
        .
      </p>
      <label>
        Отдельное сообщение · {item.name}
        <input name={'message-' + item.key} maxLength={160} placeholder="Название сообщения" />
      </label>
      <p>
        Укажите название, чтобы передать отдельное сообщение отправителя без хранения вместо текущих
        данных. Или оставьте поле пустым и дополните текущий набор.
      </p>
      {plan.datasets
        .filter((d) => !item.data.includes(d.key))
        .map((d) => (
          <label className="proposal-confirm" key={d.key}>
            <input type="checkbox" name={'data-' + item.key} value={d.key} />
            Добавить · {d.label}
          </label>
        ))}
    </details>
  );
}

function Reasoning({ plan }: { plan: Plan }) {
  return (
    <>
      <label>
        Обоснование
        <textarea
          required
          rows={4}
          maxLength={1800}
          name="rationale"
          defaultValue={plan.rationale}
        />
      </label>
      <label>
        Альтернатива
        <textarea
          required
          rows={4}
          maxLength={1800}
          name="alternative"
          defaultValue={plan.alternative}
        />
      </label>
      <label>
        Последствия
        <textarea
          required
          rows={3}
          maxLength={1800}
          name="consequences"
          defaultValue={plan.consequences}
        />
      </label>
      <label>
        Открытые вопросы, по одному на строку
        <textarea rows={3} name="unknowns" defaultValue={plan.unknowns.join('\n')} />
      </label>
      <label>
        Допущения, по одному на строку
        <textarea rows={3} name="assumptions" defaultValue={plan.assumptions.join('\n')} />
      </label>
    </>
  );
}

export function DialogueAdjustment({
  proposal: p,
  plan,
  editing,
  edit,
}: {
  proposal: ProposalView;
  plan: Plan;
  editing: boolean;
  edit: (editing: boolean) => void;
}) {
  const { pending, mutation } = useDialogueCommand(p.chat_id, p.proposal_id);
  const { form: formRef, key, save, cancel, saved } = useReviewDraft(p, editing);
  const [error, setError] = useState('');
  const submit = (form: FormData) => {
    const subject = p.data_subject_id ?? p.interaction_subject_id;
    if (!('digest' in p.requirement) || !subject || !p.review_digest) return;
    const changes = adjustment(form, plan, p.review_digest);
    const missing = changes.edits.find((e) => !e.refs.length);
    if (!changes.edits.length || missing) {
      setError('Выберите изменения и хотя бы одно основание для каждого элемента.');
      return;
    }
    mutation.mutate({
      design_scope: 'architecture_dialogue',
      operation_id: crypto.randomUUID(),
      parent_proposal_id: p.proposal_id,
      intent: 'change',
      request_text: 'Правка архитектора · ' + p.requirement.title,
      adjustment: changes,
      subject_id: subject,
      projection: p.data_subject_id ? 'data' : 'interactions',
      view_id: p.view_id,
      expected_version: p.base_version,
      expected_digest: p.base_digest,
      expected_base_head: p.base_head,
      expected_observed_head: p.observed_head,
      analysis_digest: p.requirement.digest,
      confirm_evidence: true,
    });
  };
  if (pending && !mutation.isPending)
    return <Button onClick={() => mutation.mutate(pending)}>Восстановить проверку варианта</Button>;
  if (!editing)
    return (
      <Button variant="outline" onClick={() => edit(true)}>
        Уточнить вариант вручную
      </Button>
    );
  return (
    <form
      ref={formRef}
      key={key}
      className="dialogue-editor"
      onChange={(e) => {
        save(e);
        setError('');
      }}
      onSubmit={(event) => {
        event.preventDefault();
        submit(new FormData(event.currentTarget));
      }}
    >
      <h4>Уточнение выбранного варианта</h4>
      <p>
        Снимите выбор с ненужных изменений. Исходные элементы останутся в модели. Проверка заменит
        предложение дочерним вариантом без обращения к модели ИИ. Черновик изменится только после
        принятия.
      </p>
      <fieldset disabled={mutation.isPending}>
        <Reasoning plan={plan} />
        {plan.items.map((item) => (
          <LineEditor
            saved={saved['keep-' + item.key + ':include']}
            item={item}
            plan={plan}
            key={item.key}
          />
        ))}
        <Button type="submit">Проверить мой вариант</Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            if (cancel()) edit(false);
          }}
        >
          Отменить правки
        </Button>
      </fieldset>
      {mutation.isPending && <p role="status">Проверяем весь вариант…</p>}
      {error && <p role="alert">{error}</p>}
      {mutation.isError && <p role="alert">{proposalError(mutation.error)}</p>}
    </form>
  );
}
