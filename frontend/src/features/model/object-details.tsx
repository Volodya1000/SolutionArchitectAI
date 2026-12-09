import { useEffect, useRef } from 'react';
import type { ModelView } from '../../shared/api/diagrams';
import { Button } from '../../shared/ui/button';
import { approvalName, formatValue, kindName, qualityName } from './model-format';

export function ObjectDetails({
  entry,
  close,
  changeView,
}: {
  entry: ModelView['objects'][number];
  close: () => void;
  changeView: (id: string, object?: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const object = entry.object;
  return (
    <dialog
      ref={dialog}
      className="model-object-dialog"
      aria-labelledby="model-object-title"
      onClose={close}
    >
      <div className="model-object-heading">
        <h2 id="model-object-title">{object.name}</h2>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть свойства
        </Button>
      </div>
      <dl>
        <dt>Тип</dt>
        <dd>{kindName(object.kind)}</dd>
        <dt>Предметный ID</dt>
        <dd>
          <code>{object.id}</code>
        </dd>
        <dt>Редакция объекта</dt>
        <dd>{object.revision}</dd>
        {object.owner_id && (
          <>
            <dt>Владелец</dt>
            <dd>
              <code>{object.owner_id}</code>
            </dd>
          </>
        )}
        {object.storage_id && (
          <>
            <dt>Хранилище</dt>
            <dd>
              <code>{object.storage_id}</code>
            </dd>
          </>
        )}
        {object.platform_id && (
          <>
            <dt>Платформа</dt>
            <dd>
              <code>{object.platform_id}</code>
            </dd>
          </>
        )}
        {object.alias && (
          <>
            <dt>Псевдоним</dt>
            <dd>{object.alias}</dd>
          </>
        )}
        {object.attributes.map((attribute) => (
          <div key={attribute.name}>
            <dt>{attribute.name.replaceAll('_', ' ')}</dt>
            <dd>{formatValue(attribute.value)}</dd>
          </div>
        ))}
      </dl>
      <details>
        <summary>Происхождение и контроль</summary>
        <p>
          {object.provenance.kind} · {object.provenance.author}
        </p>
        {object.provenance.fragment && <p>{object.provenance.fragment}</p>}
        <ul>
          {(object.provenance.basis ?? []).map((basis) => (
            <li key={basis}>{basis}</li>
          ))}
        </ul>
        <p>
          Контроль: {qualityName(object.quality.status)} · {object.quality.basis}
        </p>
        <p>Согласование: {approvalName(object.approval.status)}</p>
      </details>
      <h3>Используется в представлениях ({entry.usages.length})</h3>
      <ul className="model-usages">
        {entry.usages.map((usage) => (
          <li key={usage.instance_id}>
            <Button variant="outline" onClick={() => changeView(usage.view_id, object.id)}>
              {usage.view_name}
            </Button>
            <p>
              Вхождение: <code>{usage.instance_id}</code>
            </p>
            {usage.label !== object.name && <p>Локальная подпись: {usage.label}</p>}
          </li>
        ))}
      </ul>
    </dialog>
  );
}
