import { useLayoutEffect, useRef, type FormEvent } from 'react';
import { z } from 'zod';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { readStoredCommand, saveStoredCommand } from '../../../shared/storage/stored-command';

const fields = z.record(z.string(), z.union([z.boolean(), z.string()]));
type Control = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
function isControl(el: EventTarget): el is Control {
  return (
    el instanceof HTMLInputElement ||
    el instanceof HTMLTextAreaElement ||
    el instanceof HTMLSelectElement
  );
}
function check(el: Control): el is HTMLInputElement {
  return el instanceof HTMLInputElement && el.type === 'checkbox';
}
function fieldKey(el: Control) {
  return check(el) ? el.name + ':' + el.value : el.name;
}

// Save edits only, including disabled rows that FormData would omit. Never
// restore the submission itself, its operation ID or permission to accept.
export function useReviewDraft(p: ProposalView, editing: boolean) {
  const key = [
    'review-fields',
    p.task_id,
    p.proposal_id,
    p.base_version,
    p.base_digest,
    p.review_digest,
  ].join(':');
  const form = useRef<HTMLFormElement>(null);
  const read = () => readStoredCommand(key, fields) ?? {};
  const save = ({ target }: FormEvent<HTMLFormElement>) => {
    if (!isControl(target) || !target.name) return;
    saveStoredCommand(key, {
      ...read(),
      [fieldKey(target)]: check(target) ? target.checked : target.value,
    });
  };
  useLayoutEffect(() => {
    if (!editing || !form.current) return;
    const saved = readStoredCommand(key, fields);
    if (!saved) return;
    for (const control of Array.from(form.current.elements)) {
      if (!isControl(control)) continue;
      const value = saved[fieldKey(control)];
      if (check(control) && typeof value === 'boolean') control.checked = value;
      if (typeof value === 'string') control.value = value;
    }
  }, [key, editing]);
  const cancel = () => {
    if (
      Object.keys(read()).length &&
      !window.confirm('Удалить внесённые правки? После отмены останется исходный вариант.')
    )
      return false;
    saveStoredCommand(key, null);
    return true;
  };
  return { form, key, save, cancel, saved: read() };
}
