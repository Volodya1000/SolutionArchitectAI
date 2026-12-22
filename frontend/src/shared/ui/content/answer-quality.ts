export function questionable(text: string) {
  const value = text.trim().toLowerCase();
  return (
    /^(?:уточним|уточню|позже|потом|не знаю|не уверен|не решено|тест|абракадабра|tbd|todo|asdf|йцук|ыва|test)(?:$|[\s.!?,])/iu.test(
      value,
    ) ||
    !/[\p{L}\p{N}]/u.test(value) ||
    /^(.)\1{3,}$/u.test(value) ||
    /^[бвгджзйклмнпрстфхцчшщъьbcdfghjklmnpqrstvwxyz]{5,}$/iu.test(value)
  );
}
