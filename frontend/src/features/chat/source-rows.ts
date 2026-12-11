import { markdownCells, parseCodedRow } from '../../shared/ui/content/display-text';

type MarkdownNode = {
  type: string;
  value?: string | undefined;
  children?: MarkdownNode[] | undefined;
  position?:
    { start: { offset?: number | undefined }; end: { offset?: number | undefined } } | undefined;
  data?: { hProperties?: Record<string, unknown> | undefined } | undefined;
};
type MarkdownProcessor = { parse: (source: string) => MarkdownNode };

export function remarkSourceRows(this: MarkdownProcessor) {
  return (tree: MarkdownNode, file: { value: unknown }) => {
    if (typeof file.value === 'string') transformRows(tree, file.value, this);
  };
}

function transformRows(node: MarkdownNode, source: string, processor: MarkdownProcessor) {
  node.children = node.children?.map((child) => {
    const table = child.type === 'paragraph' ? sourceTable(child, source, processor) : null;
    if (table) return table;
    if (child.type !== 'code') transformRows(child, source, processor);
    return child;
  });
}

function sourceTable(
  paragraph: MarkdownNode,
  source: string,
  processor: MarkdownProcessor,
): MarkdownNode | null {
  const protectedContent = sourceRows(paragraph, source);
  if (!protectedContent) return null;
  const { rows, width } = protectedContent;
  // Reuse the configured GFM parser for cells; the view removes this synthetic header.
  const header = `|${Array.from({ length: width }, () => 'source').join('|')}|`;
  const divider = `|${Array.from({ length: width }, () => '---').join('|')}|`;
  const table = processor.parse([header, divider, ...rows].join('\n')).children?.[0];
  if (table?.type !== 'table' || table.children?.length !== rows.length + 1) return null;
  table.data = { hProperties: { 'data-source-rows': true } };
  restoreInline(table, protectedContent.nodes);
  return table;
}

function sourceRows(paragraph: MarkdownNode, source: string) {
  const start = paragraph.position?.start.offset;
  const end = paragraph.position?.end.offset;
  if (start === undefined || end === undefined) return null;
  const raw = source.slice(start, end);
  const protectedContent = protectInline(paragraph, raw, start);
  if (!protectedContent) return null;
  const rows = protectedContent.text.split('\n').map((line) => line.replace(/^\s*(?:>\s*)*/u, ''));
  const width = rowWidth(rows);
  return width ? { rows, width, nodes: protectedContent.nodes } : null;
}

function rowWidth(rows: readonly string[]): number {
  if (!rows.every(boundedRow)) return 0;
  const width = markdownCells(rows[0]!).length;
  if (width < 2 || !rows.every((row) => markdownCells(row).length === width)) return 0;
  if (rows.length === 1 && !parseCodedRow(`| ${markdownCells(rows[0]!)[0]} | source |`)) return 0;
  return width;
}

function boundedRow(line: string): boolean {
  if (!line.startsWith('|') || !line.endsWith('|')) return false;
  const escaping = /\\+$/u.exec(line.slice(0, -1))?.[0].length ?? 0;
  return escaping % 2 === 0;
}

function protectInline(paragraph: MarkdownNode, raw: string, start: number) {
  // Retain parsed links, code and formatting instead of interpreting their pipes as cells.
  let prefix = 'SOURCEINLINENODE';
  while (raw.includes(prefix)) prefix += 'X';
  const nodes = new Map<string, MarkdownNode>();
  let text = raw;
  for (const child of [...(paragraph.children ?? [])].reverse()) {
    if (child.type === 'text') continue;
    const from = child.position?.start.offset;
    const to = child.position?.end.offset;
    if (from === undefined || to === undefined || child.type === 'break') return null;
    const token = `${prefix}${nodes.size}TOKEN`;
    nodes.set(token, child);
    text = text.slice(0, from - start) + token + text.slice(to - start);
  }
  return { text, nodes };
}

function restoreInline(node: MarkdownNode, protectedNodes: ReadonlyMap<string, MarkdownNode>) {
  node.children = node.children?.flatMap((child) => {
    if (child.type !== 'text' || !child.value) {
      restoreInline(child, protectedNodes);
      return [child];
    }
    let pieces: MarkdownNode[] = [child];
    for (const [token, original] of protectedNodes)
      pieces = pieces.flatMap((piece) => replaceToken(piece, token, original));
    return pieces;
  });
}

function replaceToken(node: MarkdownNode, token: string, original: MarkdownNode): MarkdownNode[] {
  if (node.type !== 'text' || !node.value?.includes(token)) return [node];
  return node.value.split(token).flatMap((value, index) => {
    const text: MarkdownNode = { type: 'text', value };
    return index === 0 ? [text] : [original, text];
  });
}
