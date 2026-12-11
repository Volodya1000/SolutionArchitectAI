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
  const restriction = checkProposalRestriction(discussion);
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

function checkProposalRestriction(discussion: DiscussionBinding | null | undefined): string | null {
  if (discussion?.kind !== 'architecture_check') return null;
  const context = discussion.architecture_check?.check.fix_context;
  return discussionProposalContext(discussion)?.check
    ? null
    : (context?.blocked_reason ??
        'Подготовка исправления по этой проверке недоступна. Откройте текущую редакцию и актуальный отчёт.');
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
    <ProposalForm taskId={taskId} chatId={chatId} context={discussionProposalContext(discussion)} />
  );
}
