import { useMemo, useState, useSyncExternalStore } from 'react';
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
  // Keep the pane the user is working in when the two columns collapse.
  // An open picker must not hide a focused message or its modal dialog.
  const [activePane, setActivePane] = useState<'messages' | 'context'>('messages');
  const [current, select] = useState<ChatAction | null>(null);
  const visible = narrow ? activePane === 'context' : desktopPanel || current !== null;
  const controller = useMemo(() => ({ current, select }), [current]);

  function backToMessage() {
    select(null);
    setActivePane('messages');
  }

  return {
    controller,
    visible,
    panelOnly: narrow && visible,
    composing: !current || !visible,
    focusMessages: () => setActivePane('messages'),
    focusContext: () => setActivePane('context'),
    backToMessage,
    toggle: () => {
      setActivePane(visible ? 'messages' : 'context');
      if (!narrow) setDesktopPanel(!visible);
    },
  };
}
