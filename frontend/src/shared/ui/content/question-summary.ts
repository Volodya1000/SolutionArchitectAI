// Keep the original question accessible. A preview may only omit framing,
// never change a requested quantity, exception or condition into an answer.
export function questionSummary(text: string) {
  const decision =
    /^(?:Для [^.,?!]{1,60} )?необходимо (?:согласовать|утвердить|определить|уточнить) ([^.!?]+)\.\s+(?:Допустимо ли проектирование|Будет ли [^?]+до (?:их )?официального утверждения)[^?]*\?$/iu.exec(
      text.trim(),
    );
  if (decision?.[1]) {
    return (
      'Уточните ' +
      decision[1].replace(/\s+\([A-ZА-Я]+-\d+\)$/u, '').replace(/, а также согласовать /u, ' и ') +
      '.'
    );
  }
  return text.replace(/, учитывая, что это не было подтверждено(?: в рамках [^,?]+)?\?$/u, '?');
}
