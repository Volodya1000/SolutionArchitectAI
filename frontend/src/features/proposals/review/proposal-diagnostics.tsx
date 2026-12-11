import { displayText } from '../../../shared/ui/content/display-text';

const messages: Readonly<Record<string, string>> = {
  context_too_large:
    'Предложение не подготовлено: основание не поместилось в доступное окно модели.',
  schema_invalid: 'Ответ модели не соответствует формату предложения. Исправление не подготовлено.',
};

export function ProposalDiagnostics({ diagnostics }: { diagnostics: string[] }) {
  if (diagnostics.length === 0) return null;
  return (
    <section aria-label="Проверки и область покрытия">
      <h4>Проверки и область покрытия</h4>
      <ul>
        {diagnostics.map((diagnostic, index) => (
          <li key={index}>{messages[diagnostic] ?? displayText(diagnostic)}</li>
        ))}
      </ul>
    </section>
  );
}

export function ProposalOriginalDiagnostics({ diagnostics }: { diagnostics: string[] }) {
  const codes = diagnostics.filter((entry) => messages[entry] !== undefined);
  if (codes.length === 0) return null;
  return (
    <>
      <h4>Исходная диагностика</h4>
      <pre className="proposal-text">{codes.join('\n')}</pre>
    </>
  );
}
