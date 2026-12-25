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
  const [override, setOverride] = useState<boolean>();
  const [current, select] = useState<ChatAction | null>(null);
  const visible = current !== null || (override ?? !narrow);
  const controller = useMemo(() => ({ current, select }), [current]);

  function backToMessage() {
    select(null);
    if (narrow) setOverride(false);
  }

  return {
    controller,
    visible,
    panelOnly: narrow && visible,
    composing: !current,
    backToMessage,
    toggle: () => {
      select(null);
      setOverride(!visible);
    },
  };
}
