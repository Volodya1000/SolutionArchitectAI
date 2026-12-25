import { useMemo } from 'react';
import { diffArrays } from 'diff';

export type TextChange = { before: string; after: string };
type Token = { value: string; added?: boolean; removed?: boolean };

// Keep Russian words and API identifiers intact. Bare punctuation and whitespace
// are tokens too, so either side can be reconstructed character for character.
const tokensFor = (text: string) => text.match(/[\p{L}\p{M}\p{N}_]+|\s+|\S/gu) ?? [];

function changedWords({ before, after }: TextChange): Token[] {
  if (before && after && before.length + after.length < 8000) {
    const tokens = diffArrays(tokensFor(before), tokensFor(after), {
      maxEditLength: 220,
      timeout: 45,
    });
    if (tokens) return tokens.map((t) => ({ ...t, value: t.value.join('') }));
  }
  return [
    { value: before, removed: true },
    { value: after, added: true },
  ];
}

export function Words({ change, previous }: { change: TextChange; previous: boolean }) {
  const tokens = useMemo(() => changedWords(change), [change]);
  return tokens.map(({ added, removed, value }, i) => {
    if (added) return previous ? null : <ins key={i}>{value}</ins>;
    if (removed) return previous ? <del key={i}>{value}</del> : null;
    return value;
  });
}
