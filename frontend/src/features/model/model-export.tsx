import { useMutation } from '@tanstack/react-query';
import type { DiagramSource } from '../../shared/api/resources/diagrams';
import { diagramError } from '../../shared/api/resources/diagrams';
import { exportModelTable } from '../../shared/api/resources/model-export';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';

export function ModelExportButton({
  source,
  artifact,
}: {
  source: DiagramSource;
  artifact: 'data' | 'interactions';
}) {
  const { taskId } = useTaskScope();
  const mutation = useMutation({
    retry: false,
    mutationFn: () => exportModelTable(taskId, source, artifact),
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = artifact === 'data' ? 'A-02.html' : 'A-04.html';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  });
  return (
    <div>
      <Button variant="outline" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
        {mutation.isPending
          ? 'Готовим таблицу…'
          : `Скачать ${artifact === 'data' ? 'A-02' : 'A-04'} · HTML`}
      </Button>
      {mutation.isError && (
        <p role="alert">{diagramError(mutation.error)} Повторите скачивание выбранной редакции.</p>
      )}
    </div>
  );
}
