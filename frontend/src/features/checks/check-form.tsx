import { useState } from 'react';
import type { DraftView } from '../../shared/api/resources/architecture-entry';
import { checkSchema, type CheckCommand, type Report } from '../../shared/api/resources/checks';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';

export type Model = NonNullable<DraftView['model']>;
type Props = {
  model: Model;
  previous?: Report | undefined;
  send: (value: CheckCommand['declaration']) => void;
  busy: boolean;
};

const modes = {
  read: 'чтение',
  write: 'запись',
  read_write: 'чтение и запись',
  not_applicable: 'режим не указан',
};

export function CheckForm({ model, previous, send, busy }: Props) {
  const [manual, setManual] = useState(false);
  const state = useSelection(model, previous);
  const { preset, req, pin, flow, choose, select, pick } = state;
  const { names, links, subject } = flowOptions(model, manual, flow);

  const [invalid, showError] = useState(false);
  const submit = (data: FormData) => {
    const values = Object.fromEntries(data);
    const result = checkSchema.shape.declaration.safeParse({
      ...values,
      ...(!manual && !values['applies_to'] ? { applies_to: null } : {}),
      kind: manual ? 'reading' : 'deadline',
      requirement_id: req?.id,
      revision: req?.revision,
      source_id: pin?.id,
      flow_id: flow,
    });
    showError(!result.success);
    if (result.success) send(result.data);
  };
  return (
    <section className="surface-card check-form">
      <h2>Проверить черновик</h2>
      <label>
        Способ проверки
        <select
          value={manual ? 'reading' : 'deadline'}
          onChange={(e) => {
            setManual(e.target.value === 'reading');
            choose('');
            select('');
            pick('');
          }}
        >
          <option value="deadline">Срок готовности потока</option>
          <option value="reading">Подтверждение чтения человеком</option>
        </select>
      </label>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(new FormData(e.currentTarget));
        }}
      >
        <RequirementFields model={model} state={state} />
        <label>
          Проверяемый поток
          <select required value={subject?.id ?? ''} onChange={(e) => pick(e.target.value)}>
            <option value="">Выберите связь</option>
            {links.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name} · {names.get(f.source_id)} → {names.get(f.target_id)} ·{' '}
                {modes[f.semantics.access_mode]}
              </option>
            ))}
          </select>
        </label>
        {subject && (
          <p>
            {subject.name} · {names.get(subject.source_id)} → {names.get(subject.target_id)} ·{' '}
            {modes[subject.semantics.access_mode]} ·{' '}
            {subject.semantics.data_ids.map((k) => names.get(k)).join(', ')}
          </p>
        )}
        <Fields manual={manual} preset={preset} />
        {invalid && <p role="alert">Заполните поля без пустых значений.</p>}
        <Button disabled={[busy, !subject, !pin].some(Boolean)}>
          {manual ? 'Подтвердить проверенную часть' : 'Подтвердить привязку и проверить'}
        </Button>
      </form>
    </section>
  );
}

function useSelection(model: Model, previous?: Report) {
  const preset = previous?.command.declaration;
  const [id, choose] = useState(preset?.requirement_id ?? '');
  const req = model.requirements.find((r) => r.id === id);
  const pins = req?.evidence ?? [];
  const [source, select] = useState(preset?.source_id ?? '');
  const pin = pins.find((p) => p.id === source);
  const [flow, pick] = useState(preset?.flow_id ?? '');
  return { preset, req, pins, pin, flow, choose, select, pick };
}

function flowOptions(model: Model, manual: boolean, flow: string) {
  const names = new Map(model.objects.map((o) => [o.id, o.name]));
  const links = model.relationships.filter(
    (f) =>
      f.kind === 'data_flow' &&
      (!manual || ['read', 'read_write'].includes(f.semantics.access_mode)),
  );
  const subject = links.find((f) => f.id === flow);
  return { names, links, subject };
}

function RequirementFields({
  model,
  state,
}: {
  model: Model;
  state: ReturnType<typeof useSelection>;
}) {
  const { req, pins, pin, choose, select } = state;
  return (
    <>
      {' '}
      <label>
        Требование
        <select
          required
          value={req?.id ?? ''}
          onChange={(e) => {
            choose(e.target.value);
            select('');
          }}
        >
          <option value="">Выберите требование</option>
          {model.requirements.map((r) => (
            <option key={r.id} value={r.id}>
              {displayText(r.original_text).slice(0, 132)}
            </option>
          ))}
        </select>
      </label>
      {req && (
        <p>
          {displayText(req.original_text)} · ред. {req.revision}
        </p>
      )}
      <label>
        Точная цитата
        <select required value={pin?.id ?? ''} onChange={(e) => select(e.target.value)}>
          <option value="">Выберите фрагмент</option>
          {pins.map((p) => (
            <option key={p.id} value={p.id}>
              {p.quote}
            </option>
          ))}
        </select>
      </label>
      {pin && <blockquote>{pin.quote}</blockquote>}
    </>
  );
}

function Fields({
  manual,
  preset,
}: {
  manual: boolean;
  preset: Report['command']['declaration'] | undefined;
}) {
  const rule = preset?.kind === 'deadline' ? preset : undefined;
  return (
    <>
      {' '}
      {manual ? (
        <>
          <label>
            Проверенная часть
            <textarea name="scope" required maxLength={1500} />
          </label>
          <label>
            Основание подтверждения
            <textarea name="reason" required maxLength={1500} />
          </label>
          <p>Подтверждается только описанная часть. Остальное требование остаётся открытым.</p>
        </>
      ) : (
        <>
          <div className="check-clock">
            <label>
              Не позднее
              <input type="time" name="limit" required defaultValue={rule?.limit} />
            </label>
            <label>
              Часовой пояс
              <select name="zone" defaultValue={rule?.zone ?? 'UTC'}>
                <option>UTC</option>
                <option>Europe/Moscow</option>
              </select>
            </label>
          </div>
          <label>
            Условие действует для
            <select name="applies_to" defaultValue={rule?.applies_to ?? ''}>
              <option value="">Любого режима</option>
              <option value="read">Только чтения</option>
              <option value="write">Только записи</option>
              <option value="read_write">Чтения с записью</option>
            </select>
          </label>
          <label>
            Вне проверки (необязательно)
            <textarea
              name="excluded_conditions"
              maxLength={600}
              defaultValue={rule?.excluded_conditions}
            />
          </label>
          <p>
            Сравниваем поле готовности в формате ЧЧ:ММ того же дня в выбранном поясе. Отсутствие
            срока при применимом правиле — нарушение.
          </p>
        </>
      )}
    </>
  );
}
