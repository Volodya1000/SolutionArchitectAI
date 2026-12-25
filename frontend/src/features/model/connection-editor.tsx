import { X } from 'lucide-react';
import { useContext, useEffect, useId, useRef, useState } from 'react';
import type { InteractionRow } from '../../shared/api/resources/model-interactions';
import { Button } from '../../shared/ui/button';
import { ModelFacts } from './model-facts';
import { modelName } from './model-format';
import { type ConnectionTarget, type Settings, useConnectionEdit } from './use-connection-edit';

const fields = [
  ['endpoint', 'Интерфейс или метод', 'GET /catalog/items'],
  ['protocol', 'Протокол', 'HTTPS'],
  ['port', 'Порт', '443'],
  ['security', 'Защита и доступ', 'TLS 1.3, без авторизации'],
  ['mode', 'Режим вызова', 'Синхронный или асинхронный'],
] as const;

type Values = Record<(typeof fields)[number][0], string>;

function readValues(row: InteractionRow): Values {
  return {
    endpoint: row.interface?.name ?? '',
    protocol: row.protocol ?? '',
    port: row.port ?? '',
    security: row.security ?? '',
    mode: row.mode ?? '',
  };
}

function changes(previous: Values, values: Values) {
  const settings: Settings = {};
  for (const [field, label] of fields) {
    const value = values[field].trim();
    if (previous[field].trim() === value) continue;
    if (!value) return { error: 'Укажите новое значение поля «' + label + '».' };
    if (field === 'port') {
      if (!/^[1-9]\d{0,4}$/.test(value) || Number(value) > 65535)
        return { error: 'Введите целый номер порта от 1 до 65535.' };
      settings.port = Number(value);
    } else settings[field] = value;
  }
  if (!Object.keys(settings).length) return { error: 'Измените хотя бы один параметр вызова.' };
  return { settings };
}

export function EditConnection({ row }: { row: InteractionRow }) {
  const view = useContext(ModelFacts);
  const [open, setOpen] = useState(false);
  if (!view || view.source.kind !== 'draft') return null;
  const usage =
    row.usages.find((item) => item.view_id === view.projection.view_id) ?? row.usages[0];
  if (!usage) return null;
  return (
    <>
      <Button
        variant="ghost"
        aria-label={'Изменить параметры вызова «' + modelName(row.name) + '»'}
        onClick={() => setOpen(true)}
      >
        Изменить параметры
      </Button>
      {open && (
        <ConnectionDialog
          key={view.source.digest}
          row={row}
          viewId={usage.view_id}
          source={view.source}
          close={() => setOpen(false)}
        />
      )}
    </>
  );
}

function ConnectionDialog({ close, ...target }: ConnectionTarget & { close: () => void }) {
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const edit = useConnectionEdit(target);
  const initial = readValues(target.row);
  const [values, setValues] = useState(initial);
  const [error, setError] = useState('');
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const submit = () => {
    if (edit.busy) return;
    if (edit.pending) return edit.submit(edit.pending.command.connection_edit ?? {});
    const result = changes(initial, values);
    if (result.settings) edit.submit(result.settings);
    else setError(result.error);
  };
  return (
    <dialog
      ref={dialog}
      className="model-object-dialog connection-editor"
      aria-labelledby={id}
      onClose={close}
    >
      <div className="connection-heading">
        <h2 id={id}>Параметры вызова</h2>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          <X size={16} aria-hidden="true" /> Закрыть
        </Button>
      </div>
      <p>
        <strong>
          {modelName(target.row.initiator.name)} → {modelName(target.row.receiver.name)}
        </strong>
      </p>
      <p>Измените нужные поля. Перед принятием вы увидите сравнение с черновиком.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <fieldset disabled={edit.busy || !!edit.pending}>
          {fields.map(([name, label, example]) => (
            <label key={name}>
              {label}
              <input
                value={String(edit.pending?.command.connection_edit?.[name] ?? values[name])}
                maxLength={name === 'port' ? 5 : 160}
                inputMode={name === 'port' ? 'numeric' : 'text'}
                placeholder={'Например, ' + example}
                autoComplete="off"
                onChange={(event) => {
                  setValues({ ...values, [name]: event.currentTarget.value });
                  setError('');
                }}
              />
            </label>
          ))}
        </fieldset>
        <p className="data-muted">Указывайте только способ защиты. Не вводите пароли и ключи.</p>
        {edit.pending && !edit.busy && (
          <p role="status">Проверим результат предыдущего запроса с теми же параметрами.</p>
        )}
        {(error || edit.error) && <p role="alert">{error || edit.error}</p>}
        <Button type="submit" disabled={edit.busy}>
          {edit.busy
            ? 'Проверяем изменения…'
            : edit.pending
              ? 'Проверить результат'
              : 'Проверить изменения'}
        </Button>
      </form>
    </dialog>
  );
}
