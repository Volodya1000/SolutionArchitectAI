import { type QueryClient, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { scopeKey } from '../scope/task-address';
import { useTaskScope } from '../scope/task-context';

const channelName = (key: readonly unknown[]) =>
  `solutionarchitectai:clarifications:${key.join(':')}`;
const sender = crypto.randomUUID();
const subscriptions = new WeakMap<
  QueryClient,
  Map<string, { channel: BroadcastChannel; users: number }>
>();

export function useClarificationSync() {
  const { key: scopeKey } = useTaskScope();
  const client = useQueryClient();
  useEffect(() => {
    if (typeof BroadcastChannel === 'undefined') return;
    let channels = subscriptions.get(client);
    if (!channels) {
      channels = new Map();
      subscriptions.set(client, channels);
    }
    const name = channelName(scopeKey);
    let subscription = channels.get(name);
    if (!subscription) {
      const channel = new BroadcastChannel(name);
      channel.onmessage = (event: MessageEvent<unknown>) => {
        const message = event.data;
        if (
          typeof message === 'object' &&
          message !== null &&
          'sender' in message &&
          message.sender !== sender
        )
          void client.invalidateQueries({ queryKey: scopeKey });
      };
      subscription = { channel, users: 0 };
      channels.set(name, subscription);
    }
    subscription.users++;
    return () => {
      subscription.users--;
      if (subscription.users === 0) {
        subscription.channel.close();
        channels.delete(name);
      }
    };
  }, [client, scopeKey]);
}

export function announceClarificationChange(key: readonly unknown[] = scopeKey) {
  if (typeof BroadcastChannel === 'undefined') return;
  const channel = new BroadcastChannel(channelName(key));
  channel.postMessage({ sender });
  channel.close();
}
