import type { DraftView } from '../../shared/api/resources/architecture-entry';
export function launchLabel(draft: DraftView) {
  return draft.model?.objects.length
    ? 'Обновить архитектуру по требованиям'
    : 'Предложить архитектуру';
}
