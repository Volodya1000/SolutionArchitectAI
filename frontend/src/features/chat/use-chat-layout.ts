import { useMemo, useState, useSyncExternalStore, type FocusEvent } from 'react';
import type { ChatAction } from '../../shared/ui/navigation/chat-action';

const query = '(max-width: 1100px)';

function subscribe(listener: () => void) {
  const screen = window.matchMedia(query);
  screen.addEventListener('change', listener);
  return () => screen.removeEventListener('change', listener);
}

export function useChatLayout() {
  const narrow = useSyncExternalStore(subscribe, () => window.matchMedia(query).matches);
  const [desktopPanel, setDesktopPanel] = useState(true);
  // Keep active work when the columns collapse. A closed disclosure still
  // holds focus, but a passive control alone must not hide the composer.
  const [activePane, setActivePane] = useState<'messages' | 'context' | 'picker'>('messages');
  const [current, select] = useState<ChatAction | null>(null);
  const panelOnly =
    narrow && (activePane === 'context' || (activePane === 'picker' && current !== null));
  const visible = narrow ? panelOnly : desktopPanel || current !== null;
  const controller = useMemo(() => ({ current, select }), [current]);

  function backToMessage() {
    select(null);
    setActivePane('messages');
  }

  return {
    controller,
    visible,
    panelOnly,
    composing: !current || !visible,
    focusMessages: () => setActivePane('messages'),
    focusContext: ({ target }: FocusEvent<HTMLElement>) => {
      if (narrow) return;
      setActivePane(
        target.matches('input, textarea, select, [contenteditable="true"]') ? 'context' : 'picker',
      );
    },
    backToMessage,
    toggle: () => {
      setActivePane(visible ? 'messages' : 'context');
      if (!narrow) setDesktopPanel(!visible);
    },
  };
}
