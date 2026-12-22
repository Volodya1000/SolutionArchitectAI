type CitationNode = {
  type: string;
  value?: string | undefined;
  children?: CitationNode[] | undefined;
};

// Old answers can contain raw aliases without the original reference map.
// Only change the displayed label. Never infer a URL from a positional index.
export function remarkCitationLabels() {
  return (tree: CitationNode) => {
    visit(tree);
  };
}

function visit(node: CitationNode) {
  if (node.type === 'link') {
    labelLink(node);
    return;
  }
  if (node.type === 'text' && node.value) {
    node.value = node.value.replace(
      /(согласно\s+)?\[([rfqm]\d+)\]/giu,
      (_: string, according: string | undefined, id: string) =>
        (according ?? '') + label(id, Boolean(according)),
    );
  }
  node.children?.forEach(visit);
}

function label(id: string, dative: boolean) {
  switch (id.replace('[', '').toLowerCase().charAt(0)) {
    case 'r':
      return dative ? 'связанному требованию' : 'связанное требование';
    case 'q':
      return dative ? 'вопросу' : 'вопрос';
    case 'm':
      return dative ? 'модели' : 'модель';
    default:
      return dative ? 'источнику' : 'источник';
  }
}

function labelLink(node: CitationNode) {
  const single = node.children?.length === 1 ? node.children[0] : undefined;
  if (single?.type !== 'text' || !single.value) return;
  const aliases: Record<string, string> = {
    source: 'f',
    fragment: 'f',
    requirement: 'r',
    question: 'q',
    model: 'm',
  };
  single.value = single.value.replace(
    /^(?:\[?([rfqm]\d+)\]?|(source|fragment|requirement|question|model)(?:\s+\[?[rfqm]\d+\]?)?|(?:вопрос|источник|требование|модель)\s+\[?([rfqm]\d+)\]?)$/iu,
    (_: string, id: string | undefined, word: string | undefined, ru: string | undefined) =>
      label(id ?? ru ?? aliases[word?.toLowerCase() ?? ''] ?? 'f', false),
  );
}
