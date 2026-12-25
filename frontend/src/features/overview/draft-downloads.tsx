import { useMutation, useQuery } from '@tanstack/react-query';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { proposalIndexOptions } from '../../shared/api/queries/workspace-queries';
import { type ReactNode, useState } from 'react';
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
        <strong>{title}</strong>
        <label>
          Редакция комплекта
          <select value={selected} onChange={(event) => select(event.target.value)}>
            {!draft && <option value={selected}>Недоступна</option>}
            {drafts.map((d) => (
              <option key={d.digest + d.version} value={d.version}>
                №{d.version}
                {d.version === version ? ' · Текущая' : ''}
              </option>
            ))}
          </select>
        </label>
      </div>
      {draft ? (
        <SelectedDraft
          key={draft.version}
          draft={draft}
          latest={
            draft.version < version &&
            drafts.some((d) => d.version === version) && (
              <>
                <strong>Вы смотрите предыдущую редакцию</strong>
                <p>
                  В №{draft.version} нет полного комплекта схем. Принятые позже изменения видны в
                  новой редакции.
                </p>
                <Button onClick={() => select(String(version))}>
                  Перейти к редакции №{version}
                </Button>
              </>
            )
          }
        />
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

function ProposalHint({ draft }: { draft: DraftDiagramSourceOutput }) {
  const { key, taskId } = useTaskScope();
  const index = useQuery({ ...proposalIndexOptions(key, taskId), staleTime: 0 });
  const candidates = index.data?.filter(
    (item) =>
      'namespace' in item.requirement &&
      item.base_version === draft.version &&
      item.base_digest === draft.digest,
  );
  const ready = candidates?.find((item) => item.status === 'ready');
  const running = candidates?.find((item) => item.status === 'running');
  if (index.isPending) return <p role="status">Проверяем, готов ли проект…</p>;
  if (ready)
    return (
      <>
        <strong>Проект готов к проверке</strong>
        <p>
          Пока вы видите связи только в предложении. Проверьте его и нажмите «Принять в черновик».
          Схемы и каталоги появятся в новой редакции.
        </p>
        <TaskLink className="button button-primary" to={'/proposals/' + ready.proposal_id}>
          Проверить предложение
        </TaskLink>
      </>
    );
  if (running)
    return (
      <>
        <strong>Проект ещё создаётся</strong>
        <p>Когда проект будет готов, проверьте его и примите в черновик.</p>
        <TaskLink className="text-link" to={'/proposals/' + running.proposal_id}>
          Посмотреть ход работы
        </TaskLink>
      </>
    );
  return (
    <>
      <strong>Как получить схемы и каталоги</strong>
      <p>
        Откройте «Проектирование». Если проекта ещё нет, нажмите «Предложить архитектуру». Проверьте
        результат и нажмите «Принять в черновик».
      </p>
      <TaskLink className="button button-primary" to="/proposals">
        Перейти к проектированию
      </TaskLink>
    </>
  );
}

function MissingDiagrams({ preview, latest }: { preview: ExportPreview; latest: ReactNode }) {
  const data = preview.available.includes('A-03.svg');
  const calls = preview.available.includes('A-05.svg');
  if (latest) return <div className="artifact-help">{latest}</div>;
  return (
    <div className="artifact-help">
      {!data && !calls ? (
        <ProposalHint draft={preview.pin.draft} />
      ) : (
        <>
          <strong>
            В этой редакции нет полной схемы {data ? 'вызовов систем' : 'потоков данных'}
          </strong>
          <p>Проверьте состав связей в модели.</p>
          <TaskLink
            className="text-link"
            to={
              '/model?draft=' +
              preview.pin.draft.version +
              '&section=' +
              (data ? 'interactions' : 'data')
            }
          >
            Открыть модель
          </TaskLink>
        </>
      )}
    </div>
  );
}

function SelectedDraft({ draft, latest }: { draft: DraftDiagramSourceOutput; latest: ReactNode }) {
  const { key, taskId } = useTaskScope();
  const preview = useQuery({
    queryKey: [...key, 'draft-export', draft],
    queryFn: () => previewExport(taskId, draft),
    staleTime: 0,
    retry: false,
  });
  if (preview.isError) return <Retry error={preview.error} retry={() => void preview.refetch()} />;
  if (preview.isPending) return <p role="status">Сверяем версию и источники…</p>;
  return (
    <Downloads latest={latest} preview={preview.data} refresh={() => void preview.refetch()} />
  );
}

function catalogDiagram(id: string | undefined) {
  const target = id === 'A-02' ? 'A-03' : id === 'A-04' ? 'A-05' : null;
  return artifacts.find(([code]) => code === target);
}

function ExportSummary({ preview, ready }: { preview: ExportPreview; ready: boolean }) {
  // Count each viewable artifact once, regardless of its additional download formats.
  const openable = artifacts.filter(([, , files]) => preview.available.includes(files[0]));
  return (
    <div>
      <strong>
        Можно открыть {openable.length} из {artifacts.length} артефактов
      </strong>
      {!ready && <p>До подготовки схем каталоги могут быть пустыми.</p>}
      <p className="export-pending">
        <span>Открытых вопросов · {preview.questions.length}</span>
        <span>Открытых рисков · {preview.risks.length}</span>
      </p>
      {[...preview.questions, ...preview.risks].map((item, i) => (
        <p key={i}>{item}</p>
      ))}
    </div>
  );
}

function Downloads({
  preview,
  refresh,
  latest,
}: {
  preview: ExportPreview;
  latest: ReactNode;
  refresh: () => void;
}) {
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
  const diagram = catalogDiagram(opened?.[0]);
  const ready = preview.available.includes('draft.zip');
  const guidance = !ready && <MissingDiagrams preview={preview} latest={latest} />;
  return (
    <>
      {guidance}
      <div className="export-summary">
        <ExportSummary preview={preview} ready={ready} />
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
          : 'ZIP станет доступен, когда будут готовы обе схемы. Нажмите на название файла для просмотра.'}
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
                      title={file}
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
          diagramAction={
            diagram &&
            preview.available.includes(diagram[2][0]) && (
              <Button variant="outline" onClick={() => setOpened(diagram)}>
                Открыть схему
              </Button>
            )
          }
          title={opened[1]}
          guidance={guidance}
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
      {drafts.size > 0 && (
        <p className="overview-description">Для просмотра доступны файлы рабочего черновика.</p>
      )}
      <ul className="overview-artifact-list" aria-label="Состав итогового комплекта">
        {artifacts.map(([id, name]) => (
          <li key={id}>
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
