import type { SourceReturnPosition } from './source-return-state';

// Queries above the register may settle after its first layout. A browser clamps
// scrollTop to the current range; keep the saved position until that range exists.
export function restoreSourcePosition(
  register: HTMLElement,
  row: HTMLElement,
  saved: SourceReturnPosition,
  finished: () => void,
): () => void {
  const content = register.closest<HTMLElement>('.workspace-content');
  let frame = 0;
  const observer = new MutationObserver(schedule);
  function cleanup() {
    cancelAnimationFrame(frame);
    observer.disconnect();
    content?.removeEventListener('wheel', cancel);
    content?.removeEventListener('pointerdown', cancel);
    content?.removeEventListener('keydown', cancel);
  }
  function cancel() {
    finished();
    cleanup();
  }
  function restore() {
    register.scrollTop = saved.top;
    register.scrollLeft = saved.left;
    if (content) content.scrollTop = saved.contentTop;
    row.focus({ preventScroll: true });
  }
  function settle() {
    restore();
    if (
      register.scrollHeight - register.clientHeight >= saved.top &&
      (!content || content.scrollHeight - content.clientHeight >= saved.contentTop)
    ) {
      finished();
      cleanup();
    }
  }
  function schedule() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(settle);
  }
  restore();
  if (content) {
    observer.observe(content, { subtree: true, childList: true, attributes: true });
    content.addEventListener('wheel', cancel, { passive: true });
    content.addEventListener('pointerdown', cancel);
    content.addEventListener('keydown', cancel);
  }
  schedule();
  return cleanup;
}
