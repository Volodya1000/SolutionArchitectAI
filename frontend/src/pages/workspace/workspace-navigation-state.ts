import { useSyncExternalStore } from 'react';

export function useMobileNavigation() {
  return useSyncExternalStore(subscribeToViewport, isMobile, () => false);
}

function subscribeToViewport(listener: () => void) {
  const viewport = window.matchMedia('(max-width: 800px)');
  viewport.addEventListener('change', listener);
  return () => viewport.removeEventListener('change', listener);
}

function isMobile() {
  return window.matchMedia('(max-width: 800px)').matches;
}
