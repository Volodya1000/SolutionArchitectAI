import { useAuiState } from '@assistant-ui/react';
import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router';

export function useMessageAnchor() {
  const messageId = useAuiState((state) => state.message.id);
  const { hash } = useLocation();
  const ref = useRef<HTMLDivElement>(null);
  const id = `message-${messageId}`;
  useEffect(() => {
    if (hash !== `#${id}`) return;
    ref.current?.scrollIntoView({ block: 'center' });
    ref.current?.focus();
  }, [hash, id]);
  return { id, ref, tabIndex: -1 };
}
