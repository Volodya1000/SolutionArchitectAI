import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router';

// A return belongs to one history entry. Identical URLs in other entries must
// never steal focus. Discard the point on the first interaction after return.
const positions = new Map<string, { target: string; y: number }>();

export function useReturnPoint<T extends HTMLElement>(target: string) {
  const { key } = useLocation();
  const ref = useRef<T>(null);
  useEffect(() => {
    const element = ref.current;
    const saved = positions.get(key);
    const content = element?.closest<HTMLElement>('.workspace-content');
    if (!element || !content || saved?.target !== target) return;
    const details = element.closest('details');
    if (details) details.open = true;
    function position() {
      if (!content || !element || !saved) return;
      content.scrollBy?.({
        top: element.getBoundingClientRect().top - saved.y,
        behavior: 'instant',
      });
      element.focus({ preventScroll: true });
    }
    const frame = requestAnimationFrame(position);
    // Query notices and the history picker can settle after the question.
    const observer = new MutationObserver(position);
    observer.observe(content, { childList: true, subtree: true });
    function stop() {
      cancelAnimationFrame(frame);
      observer.disconnect();
      document.removeEventListener('keydown', consume, true);
      document.removeEventListener('pointerdown', consume, true);
      content?.removeEventListener('wheel', consume);
    }
    function consume() {
      positions.delete(key);
      stop();
    }
    document.addEventListener('keydown', consume, true);
    document.addEventListener('pointerdown', consume, true);
    content.addEventListener('wheel', consume, { passive: true });
    return stop;
  }, [key, target]);
  const remember = () => {
    if (!ref.current) return;
    const oldest = positions.keys().next().value;
    if (positions.size >= 20 && oldest) positions.delete(oldest);
    positions.set(key, { target, y: ref.current.getBoundingClientRect().top });
  };
  return { ref, remember };
}
