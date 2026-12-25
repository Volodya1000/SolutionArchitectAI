import { extractionSummarySchema, type ExtractionSummary } from '../../api/resources/extractions';

type Versions = NonNullable<ExtractionSummary['pipeline_versions']>;
const labels: Record<keyof Versions, string> = {
  extraction_prompt_version: 'Извлечение',
  extraction_contract_version: 'Контракт извлечения',
  clarification_prompt_version: 'Уточнения',
  clarification_contract_version: 'Контракт уточнений',
  clarification_review_prompt_version: 'Перепроверка источников',
  conflict_assessment_prompt_version: 'Проверка противоречий',
  structured_prompt_version: 'Структурированный ответ',
  extraction_context_contract_version: 'Подготовка источников',
};

const versionKeys = extractionSummarySchema.shape.pipeline_versions
  .unwrap()
  .keyof()
  .array()
  .parse(Object.keys(labels));

export function PipelineChanges({ run }: { run: ExtractionSummary }) {
  if (run.configuration_current || !run.current_pipeline_versions) return null;
  const current = run.current_pipeline_versions;
  const changes = versionKeys.filter((key) => run.pipeline_versions?.[key] !== current[key]);
  if (changes.length === 0) return null;
  return (
    <details className="notice">
      <summary>Изменения настроек анализа</summary>
      {!run.pipeline_versions && <p>Прежние версии настроек не записаны.</p>}
      {changes.map((key) => (
        <p key={key}>
          {labels[key]}:{' '}
          {run.pipeline_versions && `${run.pipeline_versions[key] ?? 'не указана'} → `}
          {current[key] ?? 'версия не зафиксирована'}
        </p>
      ))}
    </details>
  );
}
