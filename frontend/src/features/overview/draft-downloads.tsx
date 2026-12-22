import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { ArtifactPreview } from './artifact-preview';
import { Download, Eye } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { diagramSourcesOptions } from '../../shared/api/queries/diagram-queries';
import {
  downloadExport,
  exportError,
  previewExport,
} from '../../shared/api/resources/draft-export';
import type {
  DraftDiagramSourceOutput,
  ExportFile,
  ExportPreview,
} from '../../shared/api/generated/types.gen';
import { Button } from '../../shared/ui/button';

const artifacts = [
  ['A-01', 'Реестр требований и уточнений', ['A-01.html']],
  ['A-02', 'Каталог данных и матрица потоков', ['A-02.html']],
  ['A-03', 'Диаграмма потоков данных', ['A-03.svg', 'A-03.puml']],
  ['A-04', 'Каталог систем и матрица интеграций', ['A-04.html']],
  ['A-05', 'Диаграмма межсистемных взаимодействий', ['A-05.svg', 'A-05.puml']],
  ['A-06', 'Структурированная архитектурная модель', ['A-06.json']],
  ['A-07', 'Реестр решений и отчёт проверок', ['A-07.html']],
] as const satisfies readonly (readonly [string, string, readonly ExportFile[]])[];

export function DraftDownloads({ title, version }: { title: string; version: number }) {
  const { key, taskId } = useTaskScope();
  const location = useLocation();
  const navigate = useNavigate();
  const params = new URLSearchParams(location.search);
  const selected = params.get('exportDraft') ?? String(version);
  const sources = useQuery({ ...diagramSourcesOptions(key, taskId), staleTime: 0 });
  const drafts =
    sources.data?.flatMap(({ source }) => (source.kind === 'draft' ? [source] : [])) ?? [];
  const draft = drafts.find((d) => String(d.version) === selected);
  const select = (value: string) => {
    params.set('exportDraft', value);
    void navigate(
      { search: params.toString(), hash: '#overview-artifacts' },
      { preventScrollReset: true },
    );
  };
  if (sources.isPending) return <p role="status">Загружаем редакции…</p>;
  if (sources.isError) return <Retry error={sources.error} retry={() => void sources.refetch()} />;
  return (
    <>
      <div className="export-heading">
        <div>
          <strong>{title}</strong>
          <p>Черновик. Не согласовано</p>
        </div>
        <label>
          Редакция комплекта
          <select value={selected} onChange={(event) => select(event.target.value)}>
            {!draft && <option value={selected}>Недоступна</option>}
            {drafts.map((d) => (
              <option key={d.digest + d.version} value={d.version}>
                №{d.version} · {d.digest.slice(0, 12)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {draft ? (
        <SelectedDraft key={draft.version} draft={draft} />
      ) : (
        <p role="alert">Редакция недоступна. Выберите сохранённый корректный черновик.</p>
      )}
    </>
  );
}

function Retry({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <div role="alert" className="overview-warning">
      {exportError(error)}{' '}
      <Button variant="outline" onClick={retry}>
        Обновить состав
      </Button>
    </div>
  );
}

function SelectedDraft({ draft }: { draft: DraftDiagramSourceOutput }) {
  const { key, taskId } = useTaskScope();
  const preview = useQuery({
    queryKey: [...key, 'draft-export', draft],
    queryFn: () => previewExport(taskId, draft),
    staleTime: 0,
    retry: false,
  });
  if (preview.isError) return <Retry error={preview.error} retry={() => void preview.refetch()} />;
  if (preview.isPending) return <p role="status">Сверяем версию и источники…</p>;
  return <Downloads preview={preview.data} refresh={() => void preview.refetch()} />;
}

function Downloads({ preview, refresh }: { preview: ExportPreview; refresh: () => void }) {
  const [opened, setOpened] = useState<(typeof artifacts)[number] | null>(null);
  const download = useMutation({
    mutationFn: (file: ExportFile) => downloadExport(preview.pin, file),
    retry: false,
    onSuccess: (blob, file) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = file;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  });
  const ready = preview.available.includes('draft.zip');
  return (
    <>
      <div className="export-summary">
        <div>
          <strong>
            Открытых вопросов · {preview.questions.length} &nbsp; Открытых рисков ·{' '}
            {preview.risks.length}
          </strong>
          {[...preview.questions, ...preview.risks].map((item, i) => (
            <p key={i}>{item}</p>
          ))}
        </div>
        <Button
          disabled={!ready || download.isPending}
          onClick={() => download.mutate('draft.zip')}
        >
          <Download size={16} aria-hidden="true" /> Скачать ZIP
        </Button>
      </div>
      <p className="overview-description">
        {ready
          ? 'Нажмите на название, чтобы посмотреть файл. Для работы без сети скачайте ZIP и откройте index.html.'
          : 'Для ZIP нужны сохранённые виды со всеми потоками и вызовами.'}
      </p>
      {download.isPending && <p role="status">Готовим {download.variables}…</p>}
      {download.isError && (
        <Retry
          error={download.error}
          retry={() => {
            download.reset();
            refresh();
          }}
        />
      )}
      <ul className="overview-artifact-list" aria-label="Файлы черновика">
        {artifacts.map((artifact) => {
          const [id, name, files] = artifact;
          return (
            <li key={id}>
              <span className="overview-artifact-code">{id}</span>
              {preview.available.includes(files[0]) ? (
                <button
                  type="button"
                  className="artifact-open"
                  aria-label={`Открыть ${id} · ${name}`}
                  onClick={() => setOpened(artifact)}
                >
                  <Eye size={16} aria-hidden="true" />
                  {name}
                </button>
              ) : (
                <span>{name} · Недоступно в этой редакции</span>
              )}
              <div className="export-actions">
                {files.map((file) => {
                  const label = file.endsWith('puml') ? 'PlantUML' : file.slice(5).toUpperCase();
                  return (
                    <Button
                      key={file}
                      variant="outline"
                      aria-label={`Скачать ${id} · ${label}`}
                      disabled={download.isPending || !preview.available.includes(file)}
                      onClick={() => download.mutate(file)}
                    >
                      <Download size={14} aria-hidden="true" />
                      {label}
                    </Button>
                  );
                })}
              </div>
            </li>
          );
        })}
      </ul>
      {opened && (
        <ArtifactPreview
          title={opened[0] + ' · ' + opened[1]}
          files={opened[2].filter((file) => preview.available.includes(file))}
          pin={preview.pin}
          close={() => setOpened(null)}
        />
      )}
    </>
  );
}

export function ExpectedList({ drafts }: { drafts: Map<string, string> }) {
  return (
    <>
      <p className="overview-description">
        Считаются только согласованные артефакты. Наличие рабочего черновика не означает
        согласования комплекта.
      </p>
      {drafts.size > 0 && (
        <p className="overview-description">Для просмотра доступны файлы рабочего черновика.</p>
      )}
      <ul className="overview-artifact-list" aria-label="Состав итогового комплекта">
        {artifacts.map(([id, name]) => (
          <li key={id}>
            <span className="overview-artifact-code">{id}</span>
            <span>{name}</span>
            {drafts.has(id) && (
              <a className="text-link" href={drafts.get(id)} aria-label={`Открыть ${id} (JSON)`}>
                Открыть JSON
              </a>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
