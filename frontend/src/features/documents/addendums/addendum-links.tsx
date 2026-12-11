import type { ClarificationView } from '../../../shared/api/resources/clarifications';
import { DocumentVersionLabel } from '../../../shared/ui/labels/document-version-label';
import { TaskLink } from '../../../shared/ui/navigation/task-link';

export function AddendumLinks({ view }: { view: ClarificationView }) {
  const versions = new Set<string>();
  for (const decision of view.decisions) {
    if (decision.resolution === 'rejected') continue;
    const question = view.questions.find((item) => item.id === decision.question_id);
    for (const source of question?.sources ?? []) {
      if (
        source.version_id &&
        decision.source_versions.some(
          (pin) => pin.version_id === source.version_id && pin.sha256 === source.sha256,
        )
      )
        versions.add(source.version_id);
    }
  }
  if (versions.size === 0) return null;
  return (
    <section className="surface-card document-card" aria-label="Дополнение к BRD">
      <h2>Закрепить ответы в BRD</h2>
      <p className="notice">
        Выберите версию источника, подготовьте дополнение из сохранённых ответов и проверьте текст
        перед сохранением.
      </p>
      <div className="button-row">
        {[...versions].map((versionId) => (
          <TaskLink
            key={versionId}
            className="button button-outline"
            to={`/documents?version=${versionId}&run=${view.run_id}&addendum=1#brd-addendums`}
          >
            Подготовить дополнение к BRD · <DocumentVersionLabel versionId={versionId} />
          </TaskLink>
        ))}
      </div>
    </section>
  );
}
