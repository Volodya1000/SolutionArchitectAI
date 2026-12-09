import type { ResultTab } from './result-tabs';

export function resultLocation(search: URLSearchParams, hash: string) {
  const anchor = hash.slice(1);
  const tab = explicitTab(search.get('tab')) ?? linkedTab(search, anchor);
  const questionId =
    tab === 'clarifications' ? (search.get('question') ?? anchorId(anchor, 'question')) : null;
  return { tab, questionId, targetId: targetId(tab, search, anchor, questionId) };
}

function explicitTab(value: string | null): ResultTab | null {
  return value === 'requirements' || value === 'clarifications' || value === 'risks' ? value : null;
}

function linkedTab(search: URLSearchParams, anchor: string): ResultTab {
  if (search.has('question') || search.has('questions')) return 'clarifications';
  if (search.has('risk')) return 'risks';
  if (anchor.startsWith('question-') || anchor.startsWith('decision-')) return 'clarifications';
  if (anchor.startsWith('risk-')) return 'risks';
  return 'requirements';
}

function anchorId(anchor: string, kind: string): string | null {
  return anchor.startsWith(`${kind}-`) ? anchor.slice(kind.length + 1) : null;
}

function targetId(
  tab: ResultTab,
  search: URLSearchParams,
  anchor: string,
  questionId: string | null,
): string | null {
  if (tab === 'clarifications')
    return questionId ? `question-${questionId}` : anchor.startsWith('decision-') ? anchor : null;
  const kind = tab === 'risks' ? 'risk' : 'requirement';
  const id = search.get(kind) ?? anchorId(anchor, kind);
  return id ? `${kind}-${id}` : null;
}
