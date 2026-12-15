import { displayText } from './display-text';

export function RevisionProvenance({
  author,
  at,
  reason,
}: {
  author?: string | null;
  at?: string | null;
  reason?: string | null;
}) {
  if (!author || !at) return null;
  return (
    <p>
      Пересмотр: {author} · <time dateTime={at}>{new Date(at).toLocaleString('ru-RU')}</time>
      {reason && <> · {displayText(reason)}</>}
    </p>
  );
}
