import { displayTitle } from '../../shared/ui/content/display-text';

export function chatTitle(title: string): string {
  return displayTitle(title, 'Обсуждение', Number.POSITIVE_INFINITY);
}
