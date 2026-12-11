import { useRef, useState } from 'react';
import {
  catalogSchema,
  type ArchitectureCatalog,
  type DraftView,
} from '../../shared/api/resources/architecture-entry';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { downloadCatalogTemplate } from './catalog-template';
import { type useEntryCommand } from './use-entry-command';

export function CatalogImport({
  draft,
  command,
}: {
  draft: DraftView;
  command: ReturnType<typeof useEntryCommand>;
}) {
  const [preparing, setPreparing] = useState(false);
  const latestUpload = useRef(0);
  const [catalog, setCatalog] = useState<ArchitectureCatalog | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [name, setName] = useState('Компоненты системы');
  const [error, setError] = useState<string | null>(null);
  const analysis = draft.model?.analysis;
  const upload = async (file: File | undefined) => {
    const sequence = ++latestUpload.current;
    setCatalog(null);
    setSelected([]);
    setError(null);
    if (!file) return;
    if (file.size > 2_000_000) {
      setError('Размер каталога должен быть не больше 2 МБ.');
      return;
    }
    try {
      const text = await file.text();
      if (sequence !== latestUpload.current) return;
      const value = catalogSchema.parse(JSON.parse(text));
      if (new Set(value.objects.map((item) => item.id)).size !== value.objects.length)
        throw new Error('duplicate');
      setCatalog(value);
      setSelected(value.objects.map((item) => item.id));
    } catch {
      if (sequence !== latestUpload.current) return;
      setError(
        'Не удалось прочитать каталог. Нужен JSON с непустым массивом objects, уникальными UUID, name и kind.',
      );
    }
  };
  const submit = async () => {
    if (!catalog || !analysis || !draft.canonical_json) return;
    setPreparing(true);
    const bytes = new TextEncoder().encode(draft.canonical_json);
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    const expected_digest = Array.from(new Uint8Array(digest), (byte) =>
      byte.toString(16).padStart(2, '0'),
    ).join('');
    setPreparing(false);
    command.mutation.mutate({
      kind: 'catalog',
      body: {
        operation_id: crypto.randomUUID(),
        expected_version: draft.version,
        expected_digest,
        expected_analysis_id: analysis.run_id,
        expected_cycle: analysis.cycle,
        catalog,
        view_name: name.trim(),
        object_ids: selected,
      },
    });
  };
  return (
    <section className="entry-panel" aria-labelledby="catalog-title">
      <h2 id="catalog-title">Корпоративный каталог и первый вид</h2>
      <p>
        В модели ещё нет объектов. Загрузите собственный каталог, проверьте состав и выберите
        объекты первого логического вида.
      </p>
      <Button variant="outline" onClick={downloadCatalogTemplate}>
        Скачать шаблон каталога
      </Button>
      <p>Замените в шаблоне названия и ответственность своими данными и загрузите файл.</p>
      <details>
        <summary>Формат каталога JSON</summary>
        <p>
          От 1 до 200 объектов. kind: system, component, platform, actor, data или interface.
          Необязательные owner_id, storage_id и platform_id должны ссылаться на объекты каталога.
          attributes сохраняет предметные свойства.
        </p>
        <pre>{'{"objects":[{"id":"UUID объекта","name":"Название системы","kind":"system"}]}'}</pre>
        <p>Загрузка каталога не означает прохождение архитектурных проверок или согласование.</p>
      </details>
      <fieldset disabled={command.blocked || preparing}>
        <label>
          Файл каталога JSON
          <input
            type="file"
            accept=".json,application/json"
            onChange={(event) => {
              void upload(event.target.files?.[0]);
            }}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        {catalog && (
          <>
            <p>
              Объектов в файле: {catalog.objects.length}. Выбрано для вида: {selected.length}.
            </p>
            <div className="catalog-objects">
              {catalog.objects.map((item) => (
                <label key={item.id}>
                  <input
                    type="checkbox"
                    checked={selected.includes(item.id)}
                    onChange={(event) =>
                      setSelected(
                        event.target.checked
                          ? [...selected, item.id]
                          : selected.filter((id) => id !== item.id),
                      )
                    }
                  />
                  <span>{displayText(item.name)}</span>
                </label>
              ))}
            </div>
            <details>
              <summary>Сведения об объектах каталога</summary>
              <ul>
                {catalog.objects.map((item) => (
                  <li key={item.id}>
                    {item.name} · {item.kind} · <code>{item.id}</code>
                  </li>
                ))}
              </ul>
            </details>
            <label>
              Название первого вида
              <input
                value={name}
                maxLength={240}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
            <Button
              disabled={!name.trim() || selected.length === 0}
              onClick={() => {
                void submit();
              }}
            >
              Проверить и сохранить каталог с видом
            </Button>
          </>
        )}
      </fieldset>
    </section>
  );
}
