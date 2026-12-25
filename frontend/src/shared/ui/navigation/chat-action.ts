import { createContext, useContext, useState } from 'react';

export type ChatAction = 'diagram' | 'change' | 'sketch';

export const ChatActionContext = createContext<{
  current: ChatAction | null;
  select: (next: ChatAction | null) => void;
} | null>(null);

// A picker can also be used outside a conversation. In the chat a single
// controller opens one picker at a time without unmounting another draft.
export function useChatAction(action: ChatAction, initiallyOpen = false) {
  const controller = useContext(ChatActionContext);
  const [local, setLocal] = useState(initiallyOpen);
  const [visited, setVisited] = useState(initiallyOpen);
  const open = controller ? controller.current === action : local;
  function show(value: boolean) {
    if (value) setVisited(true);
    if (controller) controller.select(value ? action : null);
    else setLocal(value);
  }
  return { open, show, mounted: visited || open };
}
