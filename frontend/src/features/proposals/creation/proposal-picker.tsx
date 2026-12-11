import { useState } from 'react';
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
  const [open, setOpen] = useState(() =>
    Boolean(readStoredCommand(`pending-proposal:${taskId}:${chatId}:new`, startProposalSchema)),
  );
  return (
    <div className="proposal-picker">
      <Button
        variant="outline"
        disabled={disabled}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        Предложить изменение
      </Button>
      {open && !disabled && (
        <ProposalForm
          taskId={taskId}
          chatId={chatId}
          context={discussionProposalContext(discussion)}
        />
      )}
    </div>
  );
}
