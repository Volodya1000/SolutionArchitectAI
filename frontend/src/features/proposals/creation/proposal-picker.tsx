import { useState } from 'react';
import type { DiscussionBinding } from '../../../shared/api/resources/discussions';
import { startProposalSchema } from '../../../shared/api/resources/proposals';
import { readStoredCommand } from '../../../shared/storage/stored-command';
import { Button } from '../../../shared/ui/button';
import { discussionProposalContext, discussionProposalRestriction } from './proposal-draft';
import { ProposalForm } from './proposal-form';
export function ProposalPicker({
  taskId,
  chatId,
  discussion,
  disabled = false,
  initiallyOpen = false,
}: {
  taskId: string;
  chatId: string;
  discussion?: DiscussionBinding | null | undefined;
  disabled?: boolean;
  initiallyOpen?: boolean;
}) {
  const [open, setOpen] = useState(
    () =>
      Boolean(readStoredCommand(`pending-proposal:${taskId}:${chatId}:new`, startProposalSchema)) ||
      initiallyOpen,
  );
  const restriction = discussionProposalRestriction(discussion);
  return (
    <div className="proposal-picker">
      <Button
        variant="outline"
        disabled={disabled || restriction !== null}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        Предложить изменение
      </Button>
      <ProposalPickerContent
        open={open}
        disabled={disabled}
        restriction={restriction}
        taskId={taskId}
        chatId={chatId}
        discussion={discussion}
      />
    </div>
  );
}

function ProposalPickerContent({
  open,
  disabled,
  restriction,
  taskId,
  chatId,
  discussion,
}: {
  open: boolean;
  disabled: boolean;
  restriction: string | null;
  taskId: string;
  chatId: string;
  discussion: DiscussionBinding | null | undefined;
}) {
  if (restriction) return <p className="notice">{restriction}</p>;
  if (!open || disabled) return null;
  return (
    <>
      <h2 className="sr-only">Подготовка предложения</h2>
      <h3 className="sr-only">Основание и запрос изменения</h3>
      <ProposalForm
        taskId={taskId}
        chatId={chatId}
        context={discussionProposalContext(discussion)}
      />
    </>
  );
}
