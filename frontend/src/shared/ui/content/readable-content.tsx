import { SearchHit } from './search-hit';
import { useState } from 'react';
import {
  displaySegments,
  isMarkdownSeparator,
  displayText,
  markdownCells,
  parseCodedRow,
  parseMarkdownRow,
} from './display-text';

export function OriginalText({ text, label = 'Оригинал' }: { text: string; label?: string }) {
  const [open, setOpen] = useState(false);
  if (!text.trim()) return null;
  return (
    <details className="original-text" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{label}</summary>
      {open && <pre>{text}</pre>}
    </details>
  );
}

// A PDF table can indent every continuation under its text column.
// Keep Markdown indentation intact outside this specific layout.
function reflowRequirement(text: string) {
  if (!/^[A-ZА-ЯЁ][A-ZА-ЯЁ0-9]*-\d+ {4,}\S/u.test(text) || /[`~]|@startuml/u.test(text))
    return text;
  return text.replace(/ {4,}|\r?\n {4,}/gu, ' ');
}

export function ReadableContent({
  text: raw,
  pdfRequirement = false,
  className,
  showCode = true,
}: {
  text: string;
  className?: string;
  showCode?: boolean;
  pdfRequirement?: boolean;
}) {
  const text = pdfRequirement ? reflowRequirement(raw) : raw;
  if (isMarkdownSeparator(text)) return null;
  const lines = text.split('\n');
  const tableStart = tableStartLine(lines);
  if (tableStart >= 0)
    return <MarkdownTable lines={lines} start={tableStart} className={className} />;
  if (parseMarkdownRow(text))
    return <ProseContent text={text} className={className} showCode={showCode} />;
  const segments = displaySegments(text);
  if (segments.some((segment) => segment.code))
    return <ProtectedContent segments={segments} className={className} />;
  return <ProseContent text={text} className={className} showCode={showCode} />;
}

function ProseContent({
  text,
  className,
  showCode,
}: {
  text: string;
  className: string | undefined;
  showCode: boolean;
}) {
  const row = parseCodedRow(text);
  const cells = row ? null : parseMarkdownRow(text);
  if (cells)
    return (
      <dl className={`${className ?? 'readable-content'} readable-record`}>
        <dt>
          <SearchHit text={cells[0]!} />
        </dt>
        {cells.slice(1).map((cell, index) => (
          <dd key={index}>
            <SearchHit text={cell} />
          </dd>
        ))}
      </dl>
    );
  return (
    <div className={className ?? 'readable-content'}>
      {row && showCode && <span className="source-code">{row.code}</span>}
      <p>
        <SearchHit text={displayText(text, { omitCode: Boolean(row) })} />
      </p>
    </div>
  );
}

function MarkdownTable({
  lines,
  start,
  className,
}: {
  lines: string[];
  start: number;
  className: string | undefined;
}) {
  const header = markdownCells(lines[start]!);
  let end = start + 2;
  while (
    end < lines.length &&
    lines[end]!.includes('|') &&
    markdownCells(lines[end]!).length === header.length
  )
    end++;
  return (
    <div className={className ?? 'readable-content'}>
      {start > 0 && <ReadableContent text={lines.slice(0, start).join('\n')} />}
      <div className="table-scroll">
        <table className="workspace-table readable-table">
          <thead>
            <tr>
              {header.map((cell, index) => (
                <th key={index}>
                  <SearchHit text={cell} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.slice(start + 2, end).map((line, index) => (
              <tr key={index}>
                {markdownCells(line).map((cell, column) => (
                  <td key={column}>
                    <SearchHit text={cell} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {end < lines.length && <ReadableContent text={lines.slice(end).join('\n')} />}
    </div>
  );
}

function ProtectedContent({
  segments,
  className,
}: {
  segments: ReturnType<typeof displaySegments>;
  className: string | undefined;
}) {
  return (
    <div className={className ?? 'readable-content'}>
      {segments.map((segment, index) =>
        segment.code ? (
          <pre key={index}>
            <SearchHit text={segment.text} />
          </pre>
        ) : segment.text.trim() ? (
          <ReadableContent key={index} text={segment.text} />
        ) : null,
      )}
    </div>
  );
}

function tableStartLine(lines: string[]): number {
  const blocks = blockRanges(lines.join('\n'));
  let offset = 0;
  for (let index = 0; index + 1 < lines.length; index++) {
    const line = lines[index]!;
    const delimiter = offset + line.length + 1;
    const protectedLine = blocks.some((block) => delimiter >= block.start && delimiter < block.end);
    if (
      !protectedLine &&
      line.includes('|') &&
      /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/u.test(lines[index + 1]!)
    )
      return index;
    offset += line.length + 1;
  }
  return -1;
}

function blockRanges(text: string): { start: number; end: number }[] {
  let offset = 0;
  return displaySegments(text).flatMap((segment) => {
    const start = offset;
    offset += segment.text.length;
    return segment.code ? [{ start, end: offset }] : [];
  });
}
