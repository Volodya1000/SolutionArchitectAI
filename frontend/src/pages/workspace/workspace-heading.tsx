import { chatTitle } from '../discussions/chat-title';
import type { WorkspaceSection } from './workspace-types';
export function WorkspaceHeading({
  section,
  title,
}: {
  section: WorkspaceSection;
  title: string | undefined;
}) {
  return section === 'chat' && title ? <h1 title={chatTitle(title)}>{chatTitle(title)}</h1> : null;
}
