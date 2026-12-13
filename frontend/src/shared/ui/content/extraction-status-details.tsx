import type { ExtractionSummary } from '../../api/resources/extractions';
import { parserWarningText, pdfLayoutWarning } from '../../api/resources/documents';

function warningText(warning: string): string | null {
  if (warning === 'cross_part_semantic_review_required')
    return 'Противоречия между частями документа не проверены.';
  if (
    warning === pdfLayoutWarning ||
    /^pdf_pages_without_text:[1-9]\d*(?:,[1-9]\d*)*$/u.test(warning)
  )
    return parserWarningText(warning);
  return null;
}

export function ExtractionWarnings({ warnings }: { warnings: string[] }) {
  const unique = [...new Set(warnings)];
  const messages = unique.map(warningText);
  return (
    <>
      {messages.map((message, index) =>
        message ? (
          <p className="notice evidence-warning" key={unique[index]}>
            {message}
          </p>
        ) : null,
      )}
      {messages.includes(null) && (
        <p className="notice evidence-warning">
          Есть дополнительные ограничения обработки источника. Они перечислены в технических
          сведениях об анализе.
        </p>
      )}
    </>
  );
}

export function ExtractionTechnicalDetails({
  run,
  warnings,
}: {
  run: ExtractionSummary;
  warnings: string[];
}) {
  const unknown = warnings.filter((warning) => warningText(warning) === null);
  return (
    <details className="notice extraction-technical">
      <summary>Технические сведения об анализе</summary>
      <dl>
        <dt>Идентификатор анализа</dt>
        <dd>
          <code>{run.id}</code>
        </dd>
        {run.error_code && (
          <>
            <dt>Код ошибки</dt>
            <dd>
              <code>{run.error_code}</code>
            </dd>
          </>
        )}
      </dl>
      {unknown.length > 0 && (
        <>
          <p>Дополнительные ограничения обработки источника:</p>
          <ul>
            {unknown.map((warning) => (
              <li key={warning}>
                <code>{warning}</code>
              </li>
            ))}
          </ul>
        </>
      )}
    </details>
  );
}
