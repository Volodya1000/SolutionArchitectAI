import type { DiagramChoice } from '../../api/generated/types.gen';

export function revisionLabel(label: string, sha: string): string {
  return label
    .split(' · ')
    .filter((part) => part !== sha && part !== sha.slice(0, 8))
    .join(' · ');
}

export function diagramChoiceLabel(choice: DiagramChoice): string {
  const title =
    choice.source.kind === 'git' ? revisionLabel(choice.label, choice.source.sha) : choice.label;
  return choice.created_at
    ? title + ' · ' + new Date(choice.created_at).toLocaleString('ru-RU')
    : title;
}
