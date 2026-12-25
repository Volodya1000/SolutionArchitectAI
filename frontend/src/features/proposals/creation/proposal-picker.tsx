import { useChatAction } from '../../../shared/ui/navigation/chat-action';
import type { DiscussionBinding } from '../../../shared/api/resources/discussions';
import { startProposalSchema } from '../../../shared/api/resources/proposals';
import { readStoredCommand } from '../../../shared/storage/stored-command';
import { Button } from '../../../shared/ui/button';
import { discussionProposalContext } from './proposal-draft';
import { ProposalForm } from './proposal-form';
export function ProposalPicker({
  taskId,
  chatId,
  discussion,
  disabled = false,
}: {
  taskId: string;
  chatId: string;
  discussion?: DiscussionBinding | null | undefined;
  disabled?: boolean;
}) {
  const panel = useChatAction(
    'change',
    Boolean(readStoredCommand(`pending-proposal:${taskId}:${chatId}:new`, startProposalSchema)),
  );
  return (
    <div className="proposal-picker">
      <Button
        variant="outline"
        disabled={disabled}
        aria-expanded={panel.open}
        onClick={() => panel.show(!panel.open)}
      >
        Предложить изменение
      </Button>
      {panel.mounted && !disabled && (
        <div hidden={!panel.open} className="chat-action-sheet">
          <p className="chat-action-hint">
            ИИ подготовит вариант изменения. Черновик обновится только после вашего подтверждения.
          </p>
          <ProposalForm
            taskId={taskId}
            chatId={chatId}
            context={discussionProposalContext(discussion)}
          />
        </div>
      )}
    </div>
  );
}
