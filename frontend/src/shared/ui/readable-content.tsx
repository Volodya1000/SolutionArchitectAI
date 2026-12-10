import {
  displaySegments,
  displayText,
  markdownCells,
  parseCodedRow,
  parseMarkdownRow,
} from './display-text';

export function OriginalText({ text, label = 'Оригинал' }: { text: string; label?: string }) {
  if (!text.trim()) return null;
  return (
    <details className="original-text">
      <summary>{label}</summary>
      <pre>{text}</pre>
    </details>
  );
}

export function ReadableContent({
  text,
  className,
  showCode = true,
}: {
  text: string;
  className?: string;
  showCode?: boolean;
}) {
  const lines = text.split('\n');
  const tableStart = tableStartLine(lines);
  if (tableStart >= 0)
    return <MarkdownTable lines={lines} start={tableStart} className={className} />;
  const segments = displaySegments(text);
  if (segments.some((segment) => segment.code))
    return <ProtectedContent segments={segments} className={className} />;
  const row = parseCodedRow(text);
  const cells = row ? null : parseMarkdownRow(text);
  if (cells)
    return (
      <div className={className ?? 'readable-content'}>
        <strong>{cells[0]}</strong>
        {cells.slice(1).map((cell, index) => (
          <p key={index}>{cell}</p>
        ))}
      </div>
    );
  return (
    <div className={className ?? 'readable-content'}>
      {row && showCode && <span className="source-code">{row.code}</span>}
      <p>{displayText(text)}</p>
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
                <th key={index}>{cell}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.slice(start + 2, end).map((line, index) => (
              <tr key={index}>
                {markdownCells(line).map((cell, column) => (
                  <td key={column}>{cell}</td>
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
          <pre key={index}>{segment.text}</pre>
        ) : segment.text.trim() ? (
          <ReadableContent key={index} text={segment.text} />
        ) : null,
      )}
    </div>
  );
}

function tableStartLine(lines: string[]): number {
  let protectedBlock = false;
  for (let index = 0; index + 1 < lines.length; index++) {
    const line = lines[index]!;
    if (/^\s*(?:```|~~~|@startuml|@enduml)/u.test(line)) protectedBlock = !protectedBlock;
    if (
      !protectedBlock &&
      line.includes('|') &&
      /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/u.test(lines[index + 1]!)
    )
      return index;
  }
  return -1;
}
