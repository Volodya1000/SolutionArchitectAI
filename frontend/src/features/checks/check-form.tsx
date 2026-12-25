import { useId, useState } from 'react';
import type { DraftView } from '../../shared/api/resources/architecture-entry';
import { checkSchema, type CheckCommand, type Report } from '../../shared/api/resources/checks';
import { Button } from '../../shared/ui/button';
import { RequirementFields } from './check-requirements';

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
  const options = flowOptions(model, manual, flow);
  const hint = useId();
  const missing = missingSelection(state, Boolean(options.subject), busy);

  const [invalid, showError] = useState(false);
  const submit = (data: FormData) => {
    if (missing) return;
    const values = Object.fromEntries(
      Array.from(
        data.entries(),
        ([name, value]) => [name, typeof value === 'string' ? value.trim() : value] as const,
      ),
    );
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
      <p>
        Свяжите требование с цитатой из документа и потоком данных на схеме. Результат сохранится в
        истории этой редакции.
      </p>
      <label>
        Способ проверки
        <select
          value={manual ? 'reading' : 'deadline'}
          onChange={(e) => {
            setManual(e.target.value === 'reading');
            choose('');
            showError(false);
          }}
        >
          <option value="deadline">Сравнить срок готовности</option>
          <option value="reading">Подтвердить чтение данных вручную</option>
        </select>
      </label>
      <CheckHelp manual={manual} />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(new FormData(e.currentTarget));
        }}
      >
        <RequirementFields
          items={model.requirements}
          req={req}
          pin={pin}
          choose={choose}
          select={select}
        />
        <FlowField options={options} enabled={Boolean(pin)} manual={manual} pick={pick} />
        <fieldset className="check-fields" disabled={!pin}>
          <Fields key={pin?.id ?? 'empty'} manual={manual} preset={preset} />
        </fieldset>
        {invalid && <p role="alert">Заполните поля без пустых значений.</p>}
        {missing && (
          <p className="check-blocker" id={hint}>
            {missing}
          </p>
        )}
        <Button disabled={Boolean(missing)} aria-describedby={missing ? hint : undefined}>
          {manual ? 'Подтвердить проверенную часть' : 'Подтвердить привязку и проверить'}
        </Button>
      </form>
    </section>
  );
}

function useSelection(model: Model, previous?: Report) {
  const [preset, reset] = useState(() => {
    const rule = previous?.command.declaration;
    return rule &&
      model.requirements.some(
        (item) =>
          item.id === rule.requirement_id &&
          item.revision === rule.revision &&
          item.evidence.some((source) => source.id === rule.source_id && source.quote?.trim()),
      )
      ? rule
      : undefined;
  });
  const [id, setId] = useState(preset?.requirement_id ?? '');
  const req = model.requirements.find((r) => r.id === id);
  const pins = req?.evidence ?? [];
  const [source, setSource] = useState(preset?.source_id ?? '');
  const pin = pins.find((p) => p.id === source && p.quote?.trim());
  const [flow, pick] = useState(preset?.flow_id ?? '');
  const select = (value: string) => {
    reset(undefined);
    setSource(value);
    pick('');
  };
  const choose = (value: string) => {
    setId(value);
    select('');
  };
  return { preset, req, pin, flow, choose, select, pick };
}

function missingSelection(state: ReturnType<typeof useSelection>, ready: boolean, busy: boolean) {
  if (busy) return 'Дождитесь результата предыдущей проверки или повторите сохранённую команду.';
  if (!state.req) return 'Выберите требование.';
  if (!state.pin) return 'Выберите точную цитату из документа.';
  if (!ready) return 'Выберите проверяемый поток.';
  return '';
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

function FlowField({
  options,
  enabled,
  manual,
  pick,
}: {
  options: ReturnType<typeof flowOptions>;
  enabled: boolean;
  manual: boolean;
  pick: (id: string) => void;
}) {
  const { names, links, subject } = options;
  return (
    <>
      {' '}
      <label>
        <span>
          <span aria-hidden="true" className="check-step">
            3
          </span>{' '}
          Проверяемый поток
        </span>
        <select
          required
          aria-label="Проверяемый поток"
          disabled={!enabled || !links.length}
          value={subject?.id ?? ''}
          onChange={(e) => pick(e.target.value)}
        >
          <option value="">Выберите связь</option>
          {links.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name} · {names.get(f.source_id)} → {names.get(f.target_id)} ·{' '}
              {modes[f.semantics.access_mode]}
            </option>
          ))}
        </select>
      </label>
      {links.length === 0 && (
        <p>
          {manual
            ? 'В этой редакции нет потоков с чтением данных.'
            : 'В этой редакции нет потоков данных.'}{' '}
          Проверьте состав схемы в разделе «Модель и схемы».
        </p>
      )}
      {subject && (
        <p>
          {subject.name} · {names.get(subject.source_id)} → {names.get(subject.target_id)} ·{' '}
          {modes[subject.semantics.access_mode]} ·{' '}
          {subject.semantics.data_ids.map((k) => names.get(k)).join(', ')}
        </p>
      )}
    </>
  );
}

function CheckHelp({ manual }: { manual: boolean }) {
  return (
    <div className="check-help">
      {manual ? (
        <>
          Например, архитектор видит на схеме, что сервис читает расписание из каталога. Укажите,
          что именно проверили и на основании чего. В журнал попадёт ваше подтверждение только этой
          части.
        </>
      ) : (
        <>
          Например, отчёт нужен к 08:00 по Москве. Если в модели указана готовность к 08:15,
          проверка покажет нарушение. Время отклика в секундах нужно измерять отдельно.
        </>
      )}
    </div>
  );
}

function Fields({
  manual,
  preset,
}: {
  manual: boolean;
  preset: Report['command']['declaration'] | undefined;
}) {
  return (
    <>
      <h3>
        <span aria-hidden="true" className="check-step">
          4
        </span>{' '}
        {manual ? 'Что вы проверили' : 'Какой срок указан в требовании'}
      </h3>
      {manual ? (
        <>
          <label>
            Проверенная часть
            <textarea
              name="scope"
              required
              maxLength={1500}
              placeholder="Какие данные читает сервис и откуда"
            />
          </label>
          <label>
            Основание подтверждения
            <textarea
              name="reason"
              required
              maxLength={1500}
              placeholder="Как вы сверили поток с требованием"
            />
          </label>
        </>
      ) : (
        <>
          <DeadlineFields preset={preset} />
        </>
      )}
    </>
  );
}

function DeadlineFields({ preset }: { preset: Report['command']['declaration'] | undefined }) {
  const rule = preset?.kind === 'deadline' ? preset : undefined;
  return (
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
        Укажите время суток в формате ЧЧ:ММ и часовой пояс из документа. Если правило применимо, а
        срок в модели отсутствует, это нарушение.
      </p>
    </>
  );
}
