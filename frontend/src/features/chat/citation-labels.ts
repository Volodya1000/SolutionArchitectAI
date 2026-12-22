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
  if (single?.type === 'text' && single.value && /^\[?[rfqm]\d+\]?$/u.test(single.value))
    single.value = label(single.value, false);
}
