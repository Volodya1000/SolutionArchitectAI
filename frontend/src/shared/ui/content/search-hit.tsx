import { useContext } from 'react';
import { HighlightQuery } from './highlight-query';
export function SearchHit({ text }: { text: string }) {
  const q = useContext(HighlightQuery);
  if (!q) return text;
  const literal = q.replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
  return text
    .split(new RegExp('(' + literal + ')', 'giu'))
    .map((part, i) => (i % 2 === 1 ? <mark key={i}>{part}</mark> : part));
}
