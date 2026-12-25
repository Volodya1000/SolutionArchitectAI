import { useId, useState } from 'react';
import type { DraftView } from '../../shared/api/resources/architecture-entry';
import { checkSchema, type CheckCommand, type Report } from '../../shared/api/resources/checks';
import { Button } from '../../shared/ui/button';
import { RequirementFields } from './check-requirements';
import { timeoutSources } from './timeout-sources';

export type Model = NonNullable<DraftView['model']>;
type CheckKind = CheckCommand['declaration']['kind'];
export type CheckActions = {
  send: (value: CheckCommand['declaration']) => void;
  busy: boolean;
};
type Props = CheckActions & {
  model: Model;
  previous?: Report | undefined;
};

const modes = {
  read: 'чтение',
  write: 'запись',
  read_write: 'чтение и запись',
  not_applicable: 'режим не указан',
};
const actions: Record<CheckKind, string> = {
  deadline: 'Подтвердить привязку и проверить',
  reading: 'Подтвердить проверенную часть',
  timeout: 'Подготовить план замера',
};

const unavailable: Record<CheckKind, string> = {
  deadline: 'В этой редакции нет потоков данных.',
  reading: 'В этой редакции нет потоков с чтением данных.',
  timeout: 'В этой редакции нет потоков с указанным вызовом.',
};

function useCheckSources(model: Model, previous?: Report) {
  const [kind, setKind] = useState<CheckKind>(
    previous?.command.declaration.kind === 'timeout' ? 'timeout' : 'deadline',
  );
  const sources =
    kind === 'timeout' ? timeoutSources(model) : { items: model.requirements, omitted: false };
  return { kind, setKind, ...sources };
}

export function CheckForm({ model, previous, send, busy }: Props) {
  const { kind, setKind, items, omitted } = useCheckSources(model, previous);
  const state = useSelection(items, previous);
  const { preset, req, pin, flow, choose, select, pick } = state;
  const options = flowOptions(model, kind, flow);
  const hint = useId();
  const mismatch = timeoutAsClock(kind, state);
  const missing = missingSelection(state, Boolean(options.subject), busy, mismatch);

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
      ...(kind === 'deadline' && !values['applies_to'] ? { applies_to: null } : {}),
      kind,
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
          value={kind}
          onChange={(e) => {
            const value = e.target.value;
            if (value === 'deadline' || value === 'reading' || value === 'timeout') setKind(value);
            choose('');
            showError(false);
          }}
        >
          <option value="deadline">Сравнить срок готовности</option>
          <option value="timeout">Измерить тайм-аут вызова</option>
          <option value="reading">Подтвердить чтение данных вручную</option>
        </select>
      </label>
      <CheckHelp kind={kind} />
      {omitted && (
        <p className="notice">
          Цитаты прежних версий доступны в истории. Для нового замера выберите источник текущего
          анализа.
        </p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(new FormData(e.currentTarget));
        }}
      >
        <RequirementFields items={items} req={req} pin={pin} choose={choose} select={select} />
        <FlowField options={options} enabled={Boolean(pin)} kind={kind} pick={pick} />
        {mismatch ? (
          <Button type="button" variant="outline" onClick={() => setKind('timeout')}>
            Перейти к замеру вызова
          </Button>
        ) : (
          kind !== 'timeout' && (
            <fieldset className="check-fields" disabled={!pin}>
              <Fields key={pin?.id ?? 'empty'} manual={kind === 'reading'} preset={preset} />
            </fieldset>
          )
        )}
        {invalid && <p role="alert">Заполните поля без пустых значений.</p>}
        {missing && (
          <p className="check-blocker" id={hint}>
            {missing}
          </p>
        )}
        <Button disabled={Boolean(missing)} aria-describedby={missing ? hint : undefined}>
          {actions[kind]}
        </Button>
      </form>
    </section>
  );
}

function useSelection(items: Model['requirements'], previous?: Report) {
  const [preset, reset] = useState(() => {
    const rule = previous?.command.declaration;
    return rule &&
      items.some(
        (item) =>
          item.id === rule.requirement_id &&
          item.revision === rule.revision &&
          item.evidence.some((source) => source.id === rule.source_id && source.quote?.trim()),
      )
      ? rule
      : undefined;
  });
  const [id, setId] = useState(preset?.requirement_id ?? '');
  const req = items.find((r) => r.id === id);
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

function timeoutAsClock(kind: CheckKind, { req, pin }: ReturnType<typeof useSelection>) {
  const text = [req?.original_text, pin?.quote].join(' ');
  return kind === 'deadline' && Boolean(pin) && /тайм[-\u2010\u2011 ]?аут|\btimeout\b/iu.test(text);
}

function missingSelection(
  state: ReturnType<typeof useSelection>,
  ready: boolean,
  busy: boolean,
  mismatch: boolean,
) {
  if (busy) return 'Дождитесь результата предыдущей проверки или повторите сохранённую команду.';
  if (!state.req) return 'Выберите требование.';
  if (!state.pin) return 'Выберите точную цитату из документа.';
  if (mismatch) return 'В требовании указан тайм-аут вызова. Для его проверки нужен замер запроса.';
  if (!ready) return 'Выберите проверяемый поток.';
  return '';
}

function flowOptions(model: Model, kind: CheckKind, flow: string) {
  const names = new Map(model.objects.map((o) => [o.id, o.name]));
  const calls = new Map(
    model.relationships.filter((r) => r.kind === 'interaction').map((r) => [r.id, r]),
  );
  const links = model.relationships.filter((f) => {
    if (f.kind !== 'data_flow') return false;
    if (kind === 'timeout') return calls.has(f.semantics.interaction_id ?? '');
    return kind !== 'reading' || ['read', 'read_write'].includes(f.semantics.access_mode);
  });
  const subject = links.find((f) => f.id === flow);
  const call = kind === 'timeout' ? calls.get(subject?.semantics.interaction_id ?? '') : undefined;
  return { names, links, subject, call };
}

function FlowField({
  options,
  enabled,
  kind,
  pick,
}: {
  options: ReturnType<typeof flowOptions>;
  enabled: boolean;
  kind: CheckKind;
  pick: (id: string) => void;
}) {
  const { names, links, subject, call } = options;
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
        <p>{unavailable[kind]} Проверьте состав схемы в разделе «Модель и схемы».</p>
      )}
      {subject && (
        <p>
          {subject.name} · {names.get(subject.source_id)} → {names.get(subject.target_id)} ·{' '}
          {modes[subject.semantics.access_mode]} ·{' '}
          {subject.semantics.data_ids.map((k) => names.get(k)).join(', ')}
        </p>
      )}
      {call && (
        <strong>
          Вызов · {names.get(call.source_id)} → {names.get(call.target_id)}
        </strong>
      )}
    </>
  );
}

function CheckHelp({ kind }: { kind: CheckKind }) {
  if (kind === 'timeout')
    return (
      <div className="check-help">
        Выберите цитату с направлением вызова и пределом в секундах или миллисекундах. Например,
        «Сервис → Каталог: тайм-аут запроса не более 3 секунд». Сначала сохранится план. Заключение
        появится после загрузки результата запроса.
      </div>
    );
  return (
    <div className="check-help">
      {kind === 'reading' ? (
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
