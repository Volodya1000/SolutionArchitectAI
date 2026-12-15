import { useState } from 'react';
import { z } from 'zod';
import type { ReviewCommand, ReviewEvent } from '../../../shared/api/resources/answer-review';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { savedValue } from '../commands/saved-command';

const draftSchema = z.object({
  mode: z.enum(['view', 'edit', 'reject']),
  text: z.string(),
  basis: z.string(),
  reason: z.string(),
});
type Draft = z.infer<typeof draftSchema>;
type Props = {
  chatId: string;
  proposal: Extract<ReviewEvent, { kind: 'answer' }>;
  selected: boolean;
  current: boolean;
  canSubmit: boolean;
  submit: (command: ReviewCommand) => void;
};

export function ReviewActions({ chatId, proposal, selected, current, canSubmit, submit }: Props) {
  const { key } = useTaskScope();
  const store = savedValue(`review-draft:${chatId}:${proposal.proposal_id}`, draftSchema, key);
  const initial: Draft = { mode: 'view', ...proposal.answer, reason: '' };
  const [draft, setDraft] = useState(() => store.read() ?? initial);
  function update(next: Draft) {
    setDraft(next);
    store.save(next);
  }
  const target = () => ({
    proposal_id: proposal.proposal_id,
    expected_version: proposal.version,
    operation_id: crypto.randomUUID(),
  });
  const enabled = current && canSubmit;
  if (!selected && draft.mode === 'view') return null;
  if (draft.mode === 'view')
    return (
      <>
        <p className="notice">
          Проверьте условия в тексте. Ответ будет записан от вашего имени. Другие вопросы останутся
          без изменений. Проверка конфликта и завершение анализа выполняются отдельно.
        </p>
        <div className="review-actions">
          <Button disabled={!enabled} onClick={() => submit({ ...target(), action: 'apply' })}>
            Сохранить ответ
          </Button>
          <Button variant="outline" onClick={() => update({ ...draft, mode: 'edit' })}>
            Исправить
          </Button>
          <Button variant="ghost" onClick={() => update({ ...draft, mode: 'reject' })}>
            Отклонить предложение
          </Button>
        </div>
      </>
    );
  return (
    <section
      className="clarification-form"
      aria-label={`Черновик предложения · редакция ${proposal.version}`}
    >
      {!current && (
        <p role="status">
          Черновик прежнего предложения · редакция {proposal.version}. Доступен для просмотра и
          копирования. Применение запрещено.
        </p>
      )}
      {draft.mode === 'edit' ? (
        <>
          <label>
            Ответ со всеми условиями
            <textarea
              maxLength={16000}
              readOnly={!current}
              value={draft.text}
              onChange={(e) => update({ ...draft, text: e.target.value })}
            />
          </label>
          <label>
            Основание
            <textarea
              maxLength={16000}
              readOnly={!current}
              value={draft.basis}
              onChange={(e) => update({ ...draft, basis: e.target.value })}
            />
          </label>
          <Button
            disabled={!enabled || !draft.text.trim() || !draft.basis.trim()}
            onClick={() =>
              submit({
                ...target(),
                action: 'refine',
                answer: { text: draft.text, basis: draft.basis },
              })
            }
          >
            Создать новую редакцию
          </Button>
        </>
      ) : (
        <>
          <label>
            Причина отказа
            <textarea
              maxLength={16000}
              readOnly={!current}
              value={draft.reason}
              onChange={(e) => update({ ...draft, reason: e.target.value })}
            />
          </label>
          <Button
            disabled={!enabled || !draft.reason.trim()}
            onClick={() => submit({ ...target(), action: 'reject', reason: draft.reason })}
          >
            Подтвердить отказ
          </Button>
        </>
      )}
      <Button variant="ghost" onClick={() => update({ ...draft, mode: 'view' })}>
        Отмена
      </Button>
      <Button
        variant="ghost"
        onClick={() => {
          store.clear();
          setDraft(initial);
        }}
      >
        Удалить черновик
      </Button>
    </section>
  );
}
