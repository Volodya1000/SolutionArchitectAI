import { useEffect, useRef } from 'react';
import type { ModelView } from '../../shared/api/resources/diagrams';
import type { ModelData } from '../../shared/api/resources/model-data';
import { ModelEvidence } from './model-evidence';
import { Button } from '../../shared/ui/button';
import {
  displayText,
  distinctDisplayTexts,
  sameDisplayText,
} from '../../shared/ui/content/display-text';
import { OriginalText, ReadableContent } from '../../shared/ui/content/readable-content';
import { approvalName, attributeName, formatValue, kindName, qualityName } from './model-format';

export function ObjectDetails({
  entry,
  data,
  close,
  changeView,
  objectName,
}: {
  data: ModelData | undefined;
  entry: ModelView['objects'][number];
  close: () => void;
  changeView: (id: string, object?: string) => void;
  objectName: (id: string) => string;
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
        <h2 id="model-object-title">{displayText(object.name)}</h2>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть свойства
        </Button>
      </div>
      <dl>
        <dt>Тип</dt>
        <dd>{kindName(object.kind)}</dd>
        {object.owner_id && (
          <>
            <dt>Владелец</dt>
            <dd>{objectName(object.owner_id)}</dd>
          </>
        )}
        {object.storage_id && (
          <>
            <dt>Хранилище</dt>
            <dd>{objectName(object.storage_id)}</dd>
          </>
        )}
        {object.platform_id && (
          <>
            <dt>Платформа</dt>
            <dd>{objectName(object.platform_id)}</dd>
          </>
        )}
        {object.alias && (
          <>
            <dt>Псевдоним</dt>
            <dd>{object.alias}</dd>
          </>
        )}
        {object.attributes
          .filter((attribute) => attribute.name !== 'role')
          .map((attribute) => (
            <div key={attribute.name}>
              <dt>{attributeName(attribute.name)}</dt>
              <dd>{formatValue(attribute.value)}</dd>
            </div>
          ))}
      </dl>
      <ObjectProvenance object={object} />
      {data && (
        <>
          <h3>Связанные потоки</h3>
          {data.flows
            .filter(
              (f) =>
                f.source.id === object.id ||
                f.target.id === object.id ||
                f.data_sets.some((d) => d.id === object.id),
            )
            .map((f) => (
              <p key={f.id}>
                {f.name} · {f.source.name} → {f.target.name} ·{' '}
                {f.data_sets.map((d) => d.name).join(', ')}
              </p>
            ))}
          <ModelEvidence data={data} row={object} />
        </>
      )}
      <details>
        <summary>Технические сведения объекта</summary>
        <p>
          Предметный ID: <code>{object.id}</code>
        </p>
        <p>Редакция объекта: {object.revision}</p>
        {object.attributes
          .filter((attribute) => attribute.name === 'role')
          .map((attribute) => (
            <p key={attribute.name}>
              {attribute.name}: <code>{formatValue(attribute.value)}</code>
            </p>
          ))}
        {object.owner_id && (
          <p>
            Владелец: <code>{object.owner_id}</code>
          </p>
        )}
        {object.storage_id && (
          <p>
            Хранилище: <code>{object.storage_id}</code>
          </p>
        )}
        {object.platform_id && (
          <p>
            Платформа: <code>{object.platform_id}</code>
          </p>
        )}
        <OriginalText text={JSON.stringify(object, null, 2)} label="Исходные свойства" />
      </details>
      <h3>Используется в представлениях ({entry.usages.length})</h3>
      <ul className="model-usages">
        {entry.usages.map((usage) => (
          <li key={usage.instance_id}>
            <Button variant="outline" onClick={() => changeView(usage.view_id, object.id)}>
              {usage.view_name}
            </Button>
            <details>
              <summary>Вхождение в виде</summary>
              <p>
                Вхождение: <code>{usage.instance_id}</code>
              </p>
            </details>
            {!sameDisplayText(usage.label, object.name) && (
              <p>Локальная подпись: {displayText(usage.label)}</p>
            )}
          </li>
        ))}
      </ul>
    </dialog>
  );
}

function ObjectProvenance({ object }: { object: ModelView['objects'][number]['object'] }) {
  return (
    <details>
      <summary>Происхождение и контроль</summary>
      <p>
        {object.provenance.kind === 'manual'
          ? 'Добавлено вручную'
          : object.provenance.kind === 'ai'
            ? 'Предложено ИИ'
            : object.provenance.kind}{' '}
        · {object.provenance.author}
      </p>
      {object.provenance.fragment && <ReadableContent text={object.provenance.fragment} />}
      <ul>
        {distinctDisplayTexts(object.provenance.basis ?? []).map((basis) => (
          <li key={basis}>
            <ReadableContent text={basis} />
          </li>
        ))}
      </ul>
      <p>
        Контроль: {qualityName(object.quality.status)} · {displayText(object.quality.basis)}
      </p>
      <p>Согласование: {approvalName(object.approval.status)}</p>
    </details>
  );
}
