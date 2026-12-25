interface Offset {
  top: number;
  left: number;
}

export interface PagePosition {
  content: Offset;
  register: Offset | undefined;
  item: string | undefined;
}

function offset(node: HTMLElement): Offset {
  return { top: node.scrollTop, left: node.scrollLeft };
}

function move(node: HTMLElement, to: Offset) {
  if (node.scrollTo) node.scrollTo({ ...to, behavior: 'instant' });
  else {
    node.scrollTop = to.top;
    node.scrollLeft = to.left;
  }
  return Math.abs(node.scrollTop - to.top) < 1 && Math.abs(node.scrollLeft - to.left) < 1;
}

function restore(page: PagePosition) {
  const content = document.querySelector<HTMLElement>('#conversation .workspace-content');
  if (!content) return false;
  const register = content.querySelector<HTMLElement>('[data-source-register]');
  const item = page.item && document.getElementById(page.item);
  if (item && content.contains(item)) item.focus({ preventScroll: true });
  const moved = move(content, page.content);
  const registered = !page.register || (register && move(register, page.register));
  return moved && registered && (!page.item || !!item);
}

// Routes and their queries can resolve at different times. Retry only while the
// page is settling, and yield immediately to any user interaction.
function replay(page: PagePosition) {
  let frame = 0;
  const observer = new MutationObserver(schedule);
  const deadline = window.setTimeout(cancel, 5000);
  function cancel() {
    observer.disconnect();
    cancelAnimationFrame(frame);
    window.clearTimeout(deadline);
    document.removeEventListener('pointerdown', cancel, true);
    document.removeEventListener('keydown', cancel, true);
    document.removeEventListener('wheel', cancel, true);
  }
  function schedule() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (restore(page)) cancel();
    });
  }
  observer.observe(document.body, { subtree: true, childList: true });
  document.addEventListener('pointerdown', cancel, true);
  document.addEventListener('keydown', cancel, true);
  document.addEventListener('wheel', cancel, true);
  schedule();
  return cancel;
}

export function watchPosition(saved: PagePosition | undefined, save: (page: PagePosition) => void) {
  let item = saved?.item;
  function record(event: Event) {
    if (!(event.target instanceof Element)) return;
    const content = event.target.closest<HTMLElement>('#conversation .workspace-content');
    if (!content) return;
    if (event.type !== 'scroll') {
      item = event.target.closest(
        '[id^="requirement-"], [id^="question-"], [data-history-focus][id]',
      )?.id;
    }
    const register = content.querySelector<HTMLElement>('[data-source-register]');
    save({ content: offset(content), register: register ? offset(register) : undefined, item });
  }
  const cancel = saved && replay(saved);
  document.addEventListener('scroll', record, true);
  document.addEventListener('click', record, true);
  document.addEventListener('focusin', record, true);
  return () => {
    cancel?.();
    document.removeEventListener('scroll', record, true);
    document.removeEventListener('click', record, true);
    document.removeEventListener('focusin', record, true);
  };
}
