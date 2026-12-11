import type { Extraction } from '../../shared/api/resources/extractions';

export function ExtractionCoverageNotice({
  coverage,
  alert = false,
}: {
  coverage: Extraction['coverage'] | undefined;
  alert?: boolean;
}) {
  if (!coverage) return null;
  return (
    <p
      role={alert ? 'alert' : undefined}
      className={coverage.complete ? 'notice' : 'notice evidence-warning'}
    >
      {coverageText(coverage)}
    </p>
  );
}

function coverageText(coverage: Extraction['coverage']): string {
  if (coverage.complete) return 'Весь текст документа обработан.';
  if (coverage.total_fragments > 0 && coverage.processed_fragments === coverage.total_fragments)
    return `Все ${String(coverage.total_fragments)} фрагментов источников обработаны. Полнота результата пока не подтверждена.`;
  return `Неполное покрытие: ${String(coverage.processed_fragments)} из ${String(coverage.total_fragments)} фрагментов. Результат может содержать пропуски.`;
}
