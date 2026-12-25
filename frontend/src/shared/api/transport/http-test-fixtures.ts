import { setupServer } from 'msw/node';
import { beforeEach, expect } from 'vitest';

export function setupCheckedServer(...handlers: Parameters<typeof setupServer>) {
  const server = setupServer(...handlers);
  // A rejected fetch can be absorbed by the query client while the UI still renders.
  beforeEach(() => {
    const unhandled: string[] = [];
    const record = ({ request }: { request: Request }) => {
      unhandled.push(`${request.method} ${new URL(request.url).pathname}`);
    };
    server.events.on('request:unhandled', record);
    return () => {
      server.events.removeListener('request:unhandled', record);
      expect(unhandled).toEqual([]);
    };
  });
  return server;
}
