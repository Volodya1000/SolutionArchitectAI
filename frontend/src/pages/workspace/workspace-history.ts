import { useLayoutEffect, useRef, useState } from 'react';
import { NavigationType, useLocation, useNavigationType } from 'react-router';
import { watchPosition, type PagePosition } from './workspace-position';

interface Trail {
  keys: string[];
  current: number;
}

function trailAt(key: string): Trail {
  return { keys: [key], current: 0 };
}

function advance(trail: Trail, key: string, action: ReturnType<typeof useNavigationType>): Trail {
  const { keys, current } = trail;
  if (action === NavigationType.Pop) {
    const found = keys.indexOf(key);
    return found < 0 ? trailAt(key) : { keys, current: found };
  }
  if (action === NavigationType.Replace) {
    const replaced = [...keys];
    replaced[current] = key;
    return { keys: replaced, current };
  }
  const pushed = [...keys.slice(0, current + 1), key].slice(-100);
  return { keys: pushed, current: pushed.length - 1 };
}

export interface HistoryAvailability {
  back: boolean;
  forward: boolean;
}

// Keep the trail above the keyed task provider. Browser history owns the actual
// URLs (including filters); our controls never navigate to an unknown entry.
export function useWorkspaceHistory(settings: boolean): HistoryAvailability {
  const { key } = useLocation();
  const action = useNavigationType();
  const [trail, setTrail] = useState(() => trailAt(key));
  const positions = useRef(new Map<string, PagePosition>());
  if (trail.keys[trail.current] !== key) setTrail(advance(trail, key, action));

  useLayoutEffect(() => {
    const pages = positions.current;
    for (const oldKey of pages.keys()) {
      if (!trail.keys.includes(oldKey)) pages.delete(oldKey);
    }
    if (settings) return;
    return watchPosition(action === NavigationType.Pop ? pages.get(key) : undefined, (page) =>
      pages.set(key, page),
    );
  }, [key, action, settings, trail]);

  return { back: trail.current > 0, forward: trail.current + 1 < trail.keys.length };
}
