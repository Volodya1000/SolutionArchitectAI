import type { DocumentVersion } from '../../api/resources/documents';
import type { ExtractionSummary, Requirement } from '../../api/resources/extractions';

export function sourceLocation(value: string | null | undefined, action?: string) {
  const section = value
    ?.replace(/^(?:строк[аи]|lines?)\s+\d+(?:\s*[-–—]\s*\d+)?\s*(?:[·|]\s*)?/iu, '')
    .trim();
  if (!section) return 'Открыть цитату';
  return action ? action + ' · ' + section : section;
}

export function documentVersionLabel(
  version: DocumentVersion,
  versions?: readonly DocumentVersion[],
): string {
  const index = versions?.findIndex((item) => item.version_id === version.version_id) ?? -1;
  if (versions && index >= 0) return `${version.original_name} · v${versions.length - index}`;
  return `${version.original_name} · версия от ${new Date(version.uploaded_at).toLocaleString('ru-RU')}`;
}

export function analysisLabel(
  run: Pick<ExtractionSummary, 'created_at' | 'model' | 'analysis_scope'>,
): string {
  const fullScope = run.analysis_scope.trim();
  const scope = fullScope.length > 64 ? `${fullScope.slice(0, 61)}…` : fullScope;
  return `Анализ от ${new Date(run.created_at).toLocaleString('ru-RU')} · ${scope || run.model}`;
}

const leadingCode =
  /^\s*(?:\|\s*)?(?:\*\*)?([A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{0,11}-[0-9]{1,5})(?:\*\*)?(?=\s|[|:.)])/u;

export function requirementLabel(requirement: Requirement, position: number): string {
  const original = requirement.original_text.trim();
  const direct = leadingCode.exec(original)?.[1];
  const supported = requirement.sources.filter((source) => source.status === 'verified');
  if (direct && supported.some((source) => source.quote.includes(original))) return direct;
  // A quote can retain a table's code even when the extracted formulation omits it.
  const codes = supported.flatMap((source) => {
    const match = leadingCode.exec(source.quote);
    if (!match) return [];
    const body = source.quote.slice(match[0].length).replace(/^[\s|:.)]+|[\s|]+$/gu, '');
    return body === original ? [match[1]!] : [];
  });
  const unique = [...new Set(codes)];
  return unique.length === 1 ? unique[0]! : `Кандидат №${position + 1}`;
}

export function requirementDisplayText(requirement: Requirement): string {
  const row = /^\s*\|\s*([A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{0,11}-[0-9]{1,5})\s*\|\s*([^|]+)\s*\|\s*$/u.exec(
    requirement.normalized_text,
  );
  if (row && requirementLabel(requirement, 0) === row[1]) return row[2]!.trim();
  const text = requirement.normalized_text.trim();
  const prefix = leadingCode.exec(text)?.[1];
  if (prefix && prefix === requirementLabel(requirement, 0) && text.startsWith(prefix)) {
    const body = text.slice(prefix.length).replace(/^[.:)]?\s+/u, '');
    if (body && body !== text.slice(prefix.length)) return body;
  }
  return requirement.normalized_text;
}
